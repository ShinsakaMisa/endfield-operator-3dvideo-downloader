"""High-level application service coordinating scraper, manifest, downloader, and video processor.

Both CLI tools and the PySide6 GUI interact with the core layer exclusively through
this facade, keeping presentation strictly decoupled from scraping/IO details.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from core.downloader import (
    AssetDownloader,
    DownloadOptions,
    FileProgressCallback,
    LogCallback,
    SelectionItem,
    TaskResult,
    build_download_tasks,
    build_tasks_for_selections,
)
from core.manifest import ManifestManager
from core.models import AssetType, OperatorInfo, UpdateDiff
from core.paths import get_contour_bg_path
from core.scraper import EndfieldScraper
from core.video_processor import (
    synthesize_background_video,
    synthesize_transparent_video,
)


@dataclass(slots=True)
class SyncResult:
    operators: list[OperatorInfo]
    diff: UpdateDiff


class EndfieldService:
    """Facade for syncing operator metadata and downloading/processing assets."""

    def __init__(
        self,
        scraper: EndfieldScraper | None = None,
        manifest: ManifestManager | None = None,
        downloader: AssetDownloader | None = None,
    ) -> None:
        self.scraper = scraper or EndfieldScraper()
        self.manifest = manifest or ManifestManager()
        self.downloader = downloader or AssetDownloader()

    def load_cached_operators(self) -> list[OperatorInfo] | None:
        return self.manifest.load()

    def sync_catalog(self, on_status: LogCallback | None = None) -> SyncResult:
        """Fetch latest catalog from official website, diff against cache, and persist."""
        previous = self.manifest.load()
        current = self.scraper.fetch_operators(on_status=on_status)
        diff = self.manifest.diff(previous, current)
        self.manifest.save(current)
        return SyncResult(operators=current, diff=diff)

    def download_selections(
        self,
        selections: list[SelectionItem],
        options: DownloadOptions,
        on_progress: FileProgressCallback | None = None,
        on_log: LogCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[TaskResult]:
        """Download selected assets across multiple operators/appearances and optionally synthesize transparent videos."""
        tasks = build_tasks_for_selections(selections, options)
        if not tasks:
            if on_log:
                on_log("没有匹配的可下载资源（请检查勾选的干员、外观与资源类型）。")
            return []

        skip_spec = (
            (options.bg_transparent, options.bg_contour)
            if options.delete_raw_video_after_synthesis
            else None
        )
        results = self.downloader.download_all(
            tasks,
            on_progress=on_progress,
            on_log=on_log,
            cancel_check=cancel_check,
            skip_video_if_synthesized_exists=skip_spec,
        )

        if options.needs_synthesized_video:
            contour_bg = get_contour_bg_path() if options.bg_contour else None
            for res in results:
                if cancel_check and cancel_check():
                    break
                if res.status not in ("downloaded", "skipped") or res.task.asset_type not in (
                    AssetType.VIDEO_ENTER,
                    AssetType.VIDEO_IDLE,
                ):
                    continue
                # Skip if already fully satisfied by pre-existing synthesized outputs
                already_done = (
                    (not options.bg_transparent or res.transparent_video_path is not None)
                    and (not options.bg_contour or res.contour_video_path is not None)
                )
                if already_done:
                    continue

                all_ok = True
                if options.bg_transparent and res.transparent_video_path is None:
                    try:
                        res.transparent_video_path = synthesize_transparent_video(
                            res.target_path,
                            on_log=on_log,
                        )
                    except Exception as exc:
                        all_ok = False
                        if on_log:
                            on_log(f"透明视频合成失败（{res.target_path.name}）：{exc}")

                if options.bg_contour and res.contour_video_path is None:
                    if contour_bg is None:
                        all_ok = False
                        if on_log:
                            on_log("未找到等高线背景图资源，无法合成等高线背景视频。")
                    else:
                        try:
                            res.contour_video_path = synthesize_background_video(
                                res.target_path,
                                background_image=contour_bg,
                                on_log=on_log,
                            )
                        except Exception as exc:
                            all_ok = False
                            if on_log:
                                on_log(f"等高线背景视频合成失败（{res.target_path.name}）：{exc}")

                if all_ok and options.delete_raw_video_after_synthesis and res.target_path.is_file():
                    res.target_path.unlink(missing_ok=True)
                    res.raw_deleted = True
                    if on_log:
                        on_log(f"已删除原分屏视频（仅保留合成视频）：{res.target_path.name}")

        return results

    def download_operator(
        self,
        operator: OperatorInfo,
        appearance_mode: str,
        options: DownloadOptions,
        on_progress: FileProgressCallback | None = None,
        on_log: LogCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[TaskResult]:
        """Single-operator convenience method (kept for CLI compatibility)."""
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
        return self.download_selections(
            [sel],
            options=options,
            on_progress=on_progress,
            on_log=on_log,
            cancel_check=cancel_check,
        )
