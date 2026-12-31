"""GitHub Releases self-updater (check latest release, download new .exe, replace & restart)."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from core.scraper import DEFAULT_HEADERS
from core.version import APP_VERSION, GITHUB_REPO_SLUG, RELEASE_ASSET_NAME

UpdateProgressCallback = Callable[[int, int], None]  # (done_bytes, total_bytes)
LogCallback = Callable[[str], None]


class UpdateError(RuntimeError):
    """Raised when checking, downloading, or applying an update fails."""


@dataclass(slots=True)
class ReleaseInfo:
    tag_name: str
    version: str
    name: str
    body: str
    html_url: str
    asset_name: str | None
    download_url: str | None
    asset_size: int = 0

    @property
    def is_newer_than_current(self) -> bool:
        return is_newer_version(APP_VERSION, self.version)


def parse_version(raw: str) -> tuple[int, ...]:
    """Parse a semantic version string like 'v1.2.3' or '1.2.3' into an integer tuple."""
    cleaned = raw.strip().lstrip("vV")
    nums = [int(n) for n in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(current: str, latest: str) -> bool:
    """Return True strictly when latest > current."""
    cur = parse_version(current)
    lat = parse_version(latest)
    max_len = max(len(cur), len(lat))
    cur_padded = cur + (0,) * (max_len - len(cur))
    lat_padded = lat + (0,) * (max_len - len(lat))
    return lat_padded > cur_padded


class GitHubUpdater:
    """Checks GitHub Releases and downloads/applies Windows .exe self-updates."""

    def __init__(
        self,
        repo_slug: str = GITHUB_REPO_SLUG,
        asset_name: str = RELEASE_ASSET_NAME,
        timeout: float = 20.0,
    ) -> None:
        self.repo_slug = repo_slug
        self.asset_name = asset_name
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                **DEFAULT_HEADERS,
                "Accept": "application/vnd.github+json",
            }
        )

    def check_latest_release(self) -> ReleaseInfo:
        """Query GitHub for the latest published release.

        Tries the REST API first (for release notes & asset metadata), and automatically
        falls back to the rate-limit-free web redirect endpoint if the unauthenticated
        API quota (HTTP 403) is exhausted.
        """
        api_url = f"https://api.github.com/repos/{self.repo_slug}/releases/latest"
        try:
            resp = self.session.get(api_url, timeout=self.timeout)
        except Exception as exc:
            raise UpdateError(f"无法连接 GitHub 查询最新版本：{exc}") from exc

        if resp.status_code == 403:
            # Unauthenticated GitHub API rate-limit hit -> fallback to web redirect
            return self._check_latest_via_web_redirect()
        if resp.status_code == 404:
            raise UpdateError("GitHub 仓库尚未发布任何 Release。")
        if resp.status_code >= 400:
            raise UpdateError(f"GitHub API 返回异常状态码：HTTP {resp.status_code}")

        data = resp.json()
        tag_name = str(data.get("tag_name") or "").strip()
        if not tag_name:
            raise UpdateError("GitHub Release 数据缺少版本号标签。")

        assets = data.get("assets") or []
        chosen = None
        # Prefer exact asset name match, fallback to first .exe asset
        for asset in assets:
            if asset.get("name") == self.asset_name:
                chosen = asset
                break
        if chosen is None:
            for asset in assets:
                if str(asset.get("name", "")).lower().endswith(".exe"):
                    chosen = asset
                    break

        return ReleaseInfo(
            tag_name=tag_name,
            version=tag_name.lstrip("vV"),
            name=str(data.get("name") or tag_name),
            body=str(data.get("body") or ""),
            html_url=str(data.get("html_url") or f"https://github.com/{self.repo_slug}/releases"),
            asset_name=chosen.get("name") if chosen else None,
            download_url=chosen.get("browser_download_url") if chosen else None,
            asset_size=int(chosen.get("size", 0)) if chosen else 0,
        )

    def _check_latest_via_web_redirect(self) -> ReleaseInfo:
        """Fallback that resolves /releases/latest redirect without consuming GitHub API quota."""
        latest_url = f"https://github.com/{self.repo_slug}/releases/latest"
        try:
            resp = self.session.head(latest_url, timeout=self.timeout, allow_redirects=True)
            if resp.status_code >= 400:
                resp = self.session.get(latest_url, timeout=self.timeout, allow_redirects=True)
        except Exception as exc:
            raise UpdateError(f"无法连接 GitHub 发布页：{exc}") from exc

        final_url = resp.url
        m = re.search(r"/releases/tag/([^/?#]+)", final_url)
        if not m:
            raise UpdateError("GitHub 仓库尚未发布任何 Release。")

        tag_name = m.group(1)
        download_url = f"https://github.com/{self.repo_slug}/releases/download/{tag_name}/{self.asset_name}"

        asset_size = 0
        resolved_download_url: str | None = None
        try:
            head_asset = self.session.head(download_url, timeout=self.timeout, allow_redirects=True)
            if head_asset.status_code == 200:
                resolved_download_url = download_url
                cl = head_asset.headers.get("Content-Length")
                if cl and cl.isdigit():
                    asset_size = int(cl)
        except Exception:
            # Keep download URL usable even if HEAD probe is flaky
            resolved_download_url = download_url

        return ReleaseInfo(
            tag_name=tag_name,
            version=tag_name.lstrip("vV"),
            name=tag_name,
            body="（当前网络触发 GitHub API 匿名限流，已自动通过发布页直连解析最新版本）",
            html_url=final_url,
            asset_name=self.asset_name if resolved_download_url else None,
            download_url=resolved_download_url,
            asset_size=asset_size,
        )

    def download_release_asset(
        self,
        release: ReleaseInfo,
        dest_path: Path,
        on_progress: UpdateProgressCallback | None = None,
        on_log: LogCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Path:
        """Stream-download the release .exe to dest_path atomically via a .part file."""
        if not release.download_url:
            raise UpdateError(f"最新版本 {release.tag_name} 未附带可下载的 .exe 文件。")

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        part_path = dest_path.with_suffix(dest_path.suffix + ".part")
        part_path.unlink(missing_ok=True)

        if on_log:
            on_log(f"正在下载更新包：{release.asset_name or dest_path.name} ({release.tag_name}) ...")

        try:
            with self.session.get(
                release.download_url,
                stream=True,
                timeout=30.0,
                allow_redirects=True,
            ) as resp:
                resp.raise_for_status()
                cl = resp.headers.get("Content-Length")
                total_bytes = int(cl) if cl and cl.isdigit() else release.asset_size
                done_bytes = 0

                with part_path.open("wb") as fh:
                    for chunk in resp.iter_content(chunk_size=128 * 1024):
                        if cancel_check and cancel_check():
                            part_path.unlink(missing_ok=True)
                            raise UpdateError("用户取消了更新下载。")
                        if not chunk:
                            continue
                        fh.write(chunk)
                        done_bytes += len(chunk)
                        if on_progress:
                            on_progress(done_bytes, total_bytes)

            if release.asset_size > 0 and part_path.stat().st_size != release.asset_size:
                part_path.unlink(missing_ok=True)
                raise UpdateError("下载的更新包大小校验不一致，请重试。")

            part_path.replace(dest_path)
            if on_log:
                size_mb = dest_path.stat().st_size / 1024 / 1024
                on_log(f"更新包下载完成：{dest_path.name} ({size_mb:.2f} MB)")
            return dest_path
        except UpdateError:
            raise
        except Exception as exc:
            part_path.unlink(missing_ok=True)
            raise UpdateError(f"下载更新包失败：{exc}") from exc


def launch_replace_and_restart(
    current_exe: Path,
    new_exe: Path,
    pid: int | None = None,
    relaunch_args: str = "",
) -> Path:
    """Spawn a detached hidden PowerShell helper that waits for current PID to exit,
    replaces current_exe with new_exe, restarts current_exe, and deletes itself.

    Returns the path to the generated temporary helper script.
    """
    if os.name != "nt":
        raise UpdateError("自动覆盖重启仅支持 Windows 平台。")

    target_pid = pid if pid is not None else os.getpid()
    current_str = str(current_exe.resolve()).replace("'", "''")
    new_str = str(new_exe.resolve()).replace("'", "''")
    args_str = relaunch_args.replace("'", "''")

    script_path = Path(tempfile.gettempdir()) / f"endfield_self_update_{target_pid}.ps1"
    start_line = (
        f"Start-Process -FilePath $Target -ArgumentList '{args_str}' -WorkingDirectory (Split-Path -Parent $Target)"
        if args_str
        else "Start-Process -FilePath $Target -WorkingDirectory (Split-Path -Parent $Target)"
    )

    ps1_content = f"""$Target = '{current_str}'
$Source = '{new_str}'
$OldPid = {target_pid}

try {{
    Wait-Process -Id $OldPid -Timeout 20 -ErrorAction SilentlyContinue
}} catch {{}}

$moved = $false
for ($i = 0; $i -lt 20; $i++) {{
    try {{
        Move-Item -LiteralPath $Source -Destination $Target -Force -ErrorAction Stop
        $moved = $true
        break
    }} catch {{
        Start-Sleep -Milliseconds 500
    }}
}}

if ($moved) {{
    {start_line}
}}

Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue
"""
    script_path.write_text(ps1_content, encoding="utf-8-sig")

    creationflags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
        ],
        creationflags=creationflags,
        close_fds=True,
    )
    return script_path
