"""Background QThread workers for non-blocking network sync, downloads, and FFmpeg processing."""

from __future__ import annotations

import threading
from pathlib import Path
from PySide6.QtCore import QThread, Signal

from core.downloader import DownloadOptions
from core.models import OperatorInfo
from core.service import EndfieldService
from core.updater import GitHubUpdater, ReleaseInfo


class SyncWorker(QThread):
    """Fetches latest operator catalog from the official website in the background."""

    status_changed = Signal(str)
    sync_finished = Signal(object)  # SyncResult
    sync_failed = Signal(str)

    def __init__(self, service: EndfieldService, parent=None) -> None:
        super().__init__(parent)
        self._service = service

    def run(self) -> None:
        try:
            result = self._service.sync_catalog(
                on_status=lambda msg: self.status_changed.emit(msg)
            )
            self.sync_finished.emit(result)
        except Exception as exc:
            self.sync_failed.emit(str(exc))


class DownloadWorker(QThread):
    """Downloads selected operator assets and optionally synthesizes transparent videos."""

    log_message = Signal(str)
    progress_updated = Signal(int, int, str, int, int)  # idx, total, filename, done, total_bytes
    download_finished = Signal(list)  # list[TaskResult]
    download_failed = Signal(str)

    def __init__(
        self,
        service: EndfieldService,
        operator: OperatorInfo,
        appearance_mode: str,
        options: DownloadOptions,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._operator = operator
        self._appearance_mode = appearance_mode
        self._options = options
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        try:
            results = self._service.download_operator(
                operator=self._operator,
                appearance_mode=self._appearance_mode,
                options=self._options,
                on_progress=self._handle_progress,
                on_log=lambda msg: self.log_message.emit(msg),
                cancel_check=self._cancel_event.is_set,
            )
            self.download_finished.emit(results)
        except Exception as exc:
            self.download_failed.emit(str(exc))

    def _handle_progress(
        self,
        idx: int,
        total: int,
        task,
        done_bytes: int,
        total_bytes: int,
    ) -> None:
        filename = task.relative_path.rsplit("/", 1)[-1]
        self.progress_updated.emit(idx, total, filename, done_bytes, total_bytes)


class UpdateCheckWorker(QThread):
    """Checks GitHub Releases for a newer application version in the background."""

    check_finished = Signal(object)  # ReleaseInfo
    check_failed = Signal(str)

    def __init__(self, updater: GitHubUpdater, parent=None) -> None:
        super().__init__(parent)
        self._updater = updater

    def run(self) -> None:
        try:
            release = self._updater.check_latest_release()
            self.check_finished.emit(release)
        except Exception as exc:
            self.check_failed.emit(str(exc))


class UpdateDownloadWorker(QThread):
    """Downloads a new release .exe in the background."""

    log_message = Signal(str)
    progress_updated = Signal(int, int)  # done_bytes, total_bytes
    download_finished = Signal(object)  # Path
    download_failed = Signal(str)

    def __init__(
        self,
        updater: GitHubUpdater,
        release: ReleaseInfo,
        dest_path: Path,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._updater = updater
        self._release = release
        self._dest_path = dest_path
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            out_path = self._updater.download_release_asset(
                release=self._release,
                dest_path=self._dest_path,
                on_progress=lambda d, t: self.progress_updated.emit(d, t),
                on_log=lambda msg: self.log_message.emit(msg),
                cancel_check=self._cancel_event.is_set,
            )
            self.download_finished.emit(out_path)
        except Exception as exc:
            self.download_failed.emit(str(exc))
