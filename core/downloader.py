"""Streaming asset downloader with task planning, deduplication, resume, retry, and progress callbacks."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import requests

from core.models import AssetType, DownloadTask, OperatorInfo, SkinInfo
from core.paths import get_output_dir, sanitize_filename
from core.scraper import DEFAULT_HEADERS


@dataclass(slots=True)
class SelectionItem:
    """Represents one selected operator and which of their appearances (default / skins) to download."""

    operator: OperatorInfo
    include_default: bool = True
    skin_keys: list[str] = field(default_factory=list)

    @property
    def selected_skins(self) -> list[SkinInfo]:
        key_set = set(self.skin_keys)
        return [s for s in self.operator.skins if s.key in key_set]

    @property
    def has_any_appearance(self) -> bool:
        return self.include_default or bool(self.selected_skins)


@dataclass(slots=True)
class DownloadOptions:
    include_illust: bool = True
    include_video_enter: bool = True
    include_video_idle: bool = True
    keep_alpha_split_video: bool = True         # 下载带Alpha通道的左右两端视频
    synthesize_transparent_video: bool = False  # 下载已合成的视频（根据下方背景选择合成）
    bg_transparent: bool = True                 # 背景：透明背景 (VP9 .webm)
    bg_contour: bool = False                    # 背景：等高线灰白背景 (H.264 .mp4)
    include_portrait: bool = False
    include_avatar: bool = False

    # Backward-compatibility helper property
    @property
    def include_video_3d(self) -> bool:
        return self.include_video_enter or self.include_video_idle

    @property
    def needs_synthesized_video(self) -> bool:
        return self.synthesize_transparent_video and (self.bg_transparent or self.bg_contour)

    @property
    def needs_any_video(self) -> bool:
        return (self.include_video_enter or self.include_video_idle) and (
            self.keep_alpha_split_video or self.needs_synthesized_video
        )

    @property
    def delete_raw_video_after_synthesis(self) -> bool:
        return self.needs_synthesized_video and not self.keep_alpha_split_video


@dataclass(slots=True)
class TaskResult:
    task: DownloadTask
    target_path: Path
    status: str  # "downloaded" | "skipped" | "failed"
    bytes_size: int = 0
    error: str | None = None
    transparent_video_path: Path | None = None
    contour_video_path: Path | None = None
    raw_deleted: bool = False


# (task_index, total_tasks, task, bytes_done, bytes_total)
FileProgressCallback = Callable[[int, int, DownloadTask, int, int], None]
LogCallback = Callable[[str], None]


def summarize_video_availability(selections: list[SelectionItem]) -> tuple[bool, bool]:
    """Return (has_any_enter, has_any_idle) across all currently selected operators & appearances."""
    has_enter = False
    has_idle = False
    for item in selections:
        op = item.operator
        if item.include_default:
            if op.video_enter_url:
                has_enter = True
            if op.video_idle_url:
                has_idle = True
        for sk in item.selected_skins:
            if sk.video_enter_url:
                has_enter = True
            if sk.video_idle_url:
                has_idle = True
        if has_enter and has_idle:
            break
    return has_enter, has_idle


def build_tasks_for_selections(
    selections: list[SelectionItem],
    options: DownloadOptions,
) -> list[DownloadTask]:
    """Build ordered list of DownloadTask objects for all selected operators & appearances."""
    tasks: list[DownloadTask] = []
    want_enter = options.include_video_enter and options.needs_any_video
    want_idle = options.include_video_idle and options.needs_any_video

    for item in selections:
        operator = item.operator
        op_folder = operator.folder_name
        op_short = sanitize_filename(operator.name or operator.codename or operator.key)

        if item.include_default:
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
            if want_enter and operator.video_enter_url:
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
            if want_idle and operator.video_idle_url:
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

        for skin in item.selected_skins:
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
            if want_enter and skin.video_enter_url:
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
            if want_idle and skin.video_idle_url:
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

    return tasks


def build_download_tasks(
    operator: OperatorInfo,
    appearance_mode: str,  # "default" | "all" | skin.key
    options: DownloadOptions,
) -> list[DownloadTask]:
    """Single-operator convenience wrapper around build_tasks_for_selections."""
    if appearance_mode == "default":
        sel = SelectionItem(operator=operator, include_default=True, skin_keys=[])
    elif appearance_mode == "all":
        sel = SelectionItem(
            operator=operator,
            include_default=True,
            skin_keys=[s.key for s in operator.skins],
        )
    else:
        sel = SelectionItem(operator=operator, include_default=False, skin_keys=[appearance_mode])
    return build_tasks_for_selections([sel], options)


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
        skip_video_if_synthesized_exists: tuple[bool, bool] | None = None,
    ) -> list[TaskResult]:
        """Download all tasks.

        skip_video_if_synthesized_exists: optional (need_transparent, need_contour) when
        raw split-screen video is NOT being kept; if all requested synthesized outputs
        already exist on disk, skip re-downloading the raw .mp4.
        """
        results: list[TaskResult] = []
        total = len(tasks)

        for idx, task in enumerate(tasks, start=1):
            if cancel_check and cancel_check():
                self._log(on_log, "下载任务已取消。")
                break

            target_path = self.output_root / task.relative_path
            target_path.parent.mkdir(parents=True, exist_ok=True)

            if skip_video_if_synthesized_exists and task.asset_type in (
                AssetType.VIDEO_ENTER,
                AssetType.VIDEO_IDLE,
            ):
                need_trans, need_contour = skip_video_if_synthesized_exists
                trans_path = target_path.with_name(f"{target_path.stem}_transparent.webm")
                contour_path = target_path.with_name(f"{target_path.stem}_contour.mp4")
                trans_ok = (not need_trans) or (trans_path.is_file() and trans_path.stat().st_size > 0)
                contour_ok = (not need_contour) or (contour_path.is_file() and contour_path.stat().st_size > 0)
                if trans_ok and contour_ok and (need_trans or need_contour):
                    existing_names = []
                    total_sz = 0
                    if need_trans:
                        existing_names.append(trans_path.name)
                        total_sz += trans_path.stat().st_size
                    if need_contour:
                        existing_names.append(contour_path.name)
                        total_sz += contour_path.stat().st_size
                    self._log(on_log, f"[{idx}/{total}] 合成视频已存在，跳过下载与合成：{' / '.join(existing_names)}")
                    if on_progress:
                        on_progress(idx, total, task, total_sz, total_sz)
                    results.append(
                        TaskResult(
                            task=task,
                            target_path=target_path,
                            status="skipped",
                            bytes_size=total_sz,
                            transparent_video_path=trans_path if need_trans else None,
                            contour_video_path=contour_path if need_contour else None,
                        )
                    )
                    continue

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
                        part_path.unlink(missing_ok=True)
                        continue
                    resp.raise_for_status()

                    if resp.status_code == 200:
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
