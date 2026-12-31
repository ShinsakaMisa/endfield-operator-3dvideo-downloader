"""Streaming asset downloader with task planning, deduplication, resume, retry, and progress callbacks."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from core.models import AssetType, DownloadTask, OperatorInfo, SkinInfo
from core.paths import get_output_dir, sanitize_filename
from core.scraper import DEFAULT_HEADERS


@dataclass(slots=True)
class DownloadOptions:
    include_illust: bool = True
    include_video_3d: bool = True
    include_portrait: bool = False
    include_avatar: bool = False
    synthesize_transparent_video: bool = False


@dataclass(slots=True)
class TaskResult:
    task: DownloadTask
    target_path: Path
    status: str  # "downloaded" | "skipped" | "failed"
    bytes_size: int = 0
    error: str | None = None
    transparent_video_path: Path | None = None


# (task_index, total_tasks, task, bytes_done, bytes_total)
FileProgressCallback = Callable[[int, int, DownloadTask, int, int], None]
LogCallback = Callable[[str], None]


def build_download_tasks(
    operator: OperatorInfo,
    appearance_mode: str,  # "default" | "all" | skin.key (e.g. "perlica-anniversary")
    options: DownloadOptions,
) -> list[DownloadTask]:
    """Build ordered list of DownloadTask objects for the chosen operator & appearance(s)."""
    tasks: list[DownloadTask] = []
    op_folder = operator.folder_name
    op_short = sanitize_filename(operator.name or operator.codename or operator.key)

    def add_default() -> None:
        sub = "默认外观"
        prefix = f"{op_short}_默认外观"
        base_rel = f"{op_folder}/{sub}"

        if options.include_illust and operator.illust_url:
            tasks.append(
                DownloadTask(
                    operator_key=operator.key,
                    operator_name=operator.name,
                    appearance_label=sub,
                    asset_type=AssetType.ILLUST,
                    url=operator.illust_url,
                    relative_path=f"{base_rel}/{prefix}_立绘.png",
                )
            )
        if options.include_video_3d:
            if operator.video_enter_url:
                tasks.append(
                    DownloadTask(
                        operator_key=operator.key,
                        operator_name=operator.name,
                        appearance_label=sub,
                        asset_type=AssetType.VIDEO_ENTER,
                        url=operator.video_enter_url,
                        relative_path=f"{base_rel}/{prefix}_3D_enter.mp4",
                    )
                )
            if operator.video_idle_url:
                tasks.append(
                    DownloadTask(
                        operator_key=operator.key,
                        operator_name=operator.name,
                        appearance_label=sub,
                        asset_type=AssetType.VIDEO_IDLE,
                        url=operator.video_idle_url,
                        relative_path=f"{base_rel}/{prefix}_3D_idle.mp4",
                    )
                )
        if options.include_portrait and operator.portrait_url:
            tasks.append(
                DownloadTask(
                    operator_key=operator.key,
                    operator_name=operator.name,
                    appearance_label=sub,
                    asset_type=AssetType.PORTRAIT,
                    url=operator.portrait_url,
                    relative_path=f"{base_rel}/{prefix}_半身像.png",
                )
            )
        if options.include_avatar and operator.avatar_url:
            tasks.append(
                DownloadTask(
                    operator_key=operator.key,
                    operator_name=operator.name,
                    appearance_label=sub,
                    asset_type=AssetType.AVATAR,
                    url=operator.avatar_url,
                    relative_path=f"{base_rel}/{prefix}_头像.png",
                )
            )

    def add_skin(skin: SkinInfo) -> None:
        skin_label = sanitize_filename(skin.name or skin.skin_id)
        sub = f"时装_{skin_label}"
        prefix = f"{op_short}_{skin_label}"
        base_rel = f"{op_folder}/{sub}"

        if options.include_illust and skin.illust_url:
            tasks.append(
                DownloadTask(
                    operator_key=operator.key,
                    operator_name=operator.name,
                    appearance_label=skin.name or skin.skin_id,
                    asset_type=AssetType.ILLUST,
                    url=skin.illust_url,
                    relative_path=f"{base_rel}/{prefix}_立绘.png",
                )
            )
        if options.include_video_3d:
            if skin.video_enter_url:
                tasks.append(
                    DownloadTask(
                        operator_key=operator.key,
                        operator_name=operator.name,
                        appearance_label=skin.name or skin.skin_id,
                        asset_type=AssetType.VIDEO_ENTER,
                        url=skin.video_enter_url,
                        relative_path=f"{base_rel}/{prefix}_3D_enter.mp4",
                    )
                )
            if skin.video_idle_url:
                tasks.append(
                    DownloadTask(
                        operator_key=operator.key,
                        operator_name=operator.name,
                        appearance_label=skin.name or skin.skin_id,
                        asset_type=AssetType.VIDEO_IDLE,
                        url=skin.video_idle_url,
                        relative_path=f"{base_rel}/{prefix}_3D_idle.mp4",
                    )
                )

    if appearance_mode == "default":
        add_default()
    elif appearance_mode == "all":
        add_default()
        for sk in operator.skins:
            add_skin(sk)
    else:
        matched = next((s for s in operator.skins if s.key == appearance_mode), None)
        if matched is not None:
            add_skin(matched)

    return tasks


class AssetDownloader:
    """Handles streaming HTTP downloads with resume, deduplication, and retries."""

    def __init__(
        self,
        output_root: Path | None = None,
        max_retries: int = 3,
        timeout: float = 30.0,
        chunk_size: int = 64 * 1024,
    ) -> None:
        self.output_root = output_root or get_output_dir()
        self.max_retries = max_retries
        self.timeout = timeout
        self.chunk_size = chunk_size
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def download_all(
        self,
        tasks: list[DownloadTask],
        on_progress: FileProgressCallback | None = None,
        on_log: LogCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[TaskResult]:
        results: list[TaskResult] = []
        total = len(tasks)

        for idx, task in enumerate(tasks, start=1):
            if cancel_check and cancel_check():
                self._log(on_log, "下载任务已取消。")
                break

            target_path = self.output_root / task.relative_path
            target_path.parent.mkdir(parents=True, exist_ok=True)

            res = self._download_one(idx, total, task, target_path, on_progress, on_log, cancel_check)
            results.append(res)

        return results

    def _download_one(
        self,
        idx: int,
        total: int,
        task: DownloadTask,
        target_path: Path,
        on_progress: FileProgressCallback | None,
        on_log: LogCallback | None,
        cancel_check: Callable[[], bool] | None,
    ) -> TaskResult:
        # Check remote content-length for deduplication
        remote_size = self._probe_remote_size(task.url)
        if target_path.is_file():
            local_size = target_path.stat().st_size
            if local_size > 0 and (remote_size is None or local_size == remote_size):
                self._log(on_log, f"[{idx}/{total}] 已存在，跳过：{task.relative_path}")
                if on_progress:
                    on_progress(idx, total, task, local_size, local_size)
                return TaskResult(
                    task=task,
                    target_path=target_path,
                    status="skipped",
                    bytes_size=local_size,
                )

        part_path = target_path.with_suffix(target_path.suffix + ".part")
        last_err: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                existing = part_path.stat().st_size if part_path.is_file() else 0
                headers: dict[str, str] = {}
                mode = "wb"
                if existing > 0 and (remote_size is None or existing < remote_size):
                    headers["Range"] = f"bytes={existing}-"
                    mode = "ab"
                else:
                    existing = 0

                self._log(
                    on_log,
                    f"[{idx}/{total}] 正在下载：{task.relative_path}"
                    + (f"（第 {attempt} 次重试）" if attempt > 1 else ""),
                )

                with self.session.get(
                    task.url,
                    headers=headers,
                    stream=True,
                    timeout=self.timeout,
                ) as resp:
                    if resp.status_code == 416:
                        # Range not satisfiable: restart fresh
                        part_path.unlink(missing_ok=True)
                        continue
                    resp.raise_for_status()

                    if resp.status_code == 200:
                        # Server ignored Range; overwrite from 0
                        existing = 0
                        mode = "wb"

                    content_len = resp.headers.get("Content-Length")
                    total_bytes = (
                        existing + int(content_len)
                        if content_len and content_len.isdigit()
                        else (remote_size or 0)
                    )
                    done_bytes = existing

                    with part_path.open(mode) as fh:
                        for chunk in resp.iter_content(chunk_size=self.chunk_size):
                            if cancel_check and cancel_check():
                                return TaskResult(
                                    task=task,
                                    target_path=target_path,
                                    status="failed",
                                    error="用户取消下载",
                                )
                            if not chunk:
                                continue
                            fh.write(chunk)
                            done_bytes += len(chunk)
                            if on_progress:
                                on_progress(idx, total, task, done_bytes, total_bytes)

                part_path.replace(target_path)
                final_size = target_path.stat().st_size
                self._log(
                    on_log,
                    f"[{idx}/{total}] 下载完成：{task.relative_path} ({final_size / 1024 / 1024:.2f} MB)",
                )
                return TaskResult(
                    task=task,
                    target_path=target_path,
                    status="downloaded",
                    bytes_size=final_size,
                )
            except Exception as exc:
                last_err = exc
                self._log(on_log, f"[{idx}/{total}] 下载异常（尝试 {attempt}/{self.max_retries}）：{exc}")
                if attempt < self.max_retries:
                    time.sleep(1.5 * attempt)

        return TaskResult(
            task=task,
            target_path=target_path,
            status="failed",
            error=str(last_err) if last_err else "未知下载错误",
        )

    def _probe_remote_size(self, url: str) -> int | None:
        try:
            resp = self.session.head(url, timeout=10.0, allow_redirects=True)
            if resp.status_code == 200:
                cl = resp.headers.get("Content-Length")
                if cl and cl.isdigit():
                    return int(cl)
        except Exception:
            pass
        return None

    @staticmethod
    def _log(cb: LogCallback | None, msg: str) -> None:
        if cb:
            cb(msg)
