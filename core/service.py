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
    TaskResult,
    build_download_tasks,
)
from core.manifest import ManifestManager
from core.models import AssetType, OperatorInfo, UpdateDiff
from core.scraper import EndfieldScraper
from core.video_processor import synthesize_transparent_video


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

    def download_operator(
        self,
        operator: OperatorInfo,
        appearance_mode: str,
        options: DownloadOptions,
        on_progress: FileProgressCallback | None = None,
        on_log: LogCallback | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> list[TaskResult]:
        """Download selected assets and optionally synthesize transparent videos."""
        tasks = build_download_tasks(operator, appearance_mode, options)
        if not tasks:
            if on_log:
                on_log("没有匹配的可下载资源（请检查勾选的资源类型或该外观是否有对应文件）。")
            return []

        results = self.downloader.download_all(
            tasks,
            on_progress=on_progress,
            on_log=on_log,
            cancel_check=cancel_check,
        )

        if options.synthesize_transparent_video:
            for res in results:
                if cancel_check and cancel_check():
                    break
                if res.status in ("downloaded", "skipped") and res.task.asset_type in (
                    AssetType.VIDEO_ENTER,
                    AssetType.VIDEO_IDLE,
                ):
                    try:
                        res.transparent_video_path = synthesize_transparent_video(
                            res.target_path,
                            on_log=on_log,
                        )
                    except Exception as exc:
                        if on_log:
                            on_log(f"透明视频合成失败（{res.target_path.name}）：{exc}")

        return results
