"""Main desktop window for Arknights: Endfield Operator Asset Downloader."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.downloader import DownloadOptions, TaskResult
from core.models import OperatorInfo
from core.paths import get_output_dir
from core.service import EndfieldService, SyncResult
from core.updater import GitHubUpdater, ReleaseInfo, launch_replace_and_restart
from core.version import APP_VERSION
from core.video_processor import is_ffmpeg_available
from gui.widgets import SearchableOperatorComboBox
from gui.workers import (
    DownloadWorker,
    SyncWorker,
    UpdateCheckWorker,
    UpdateDownloadWorker,
)


APP_STYLESHEET = """
QMainWindow, QScrollArea {
    background-color: #f5f6f8;
}
QGroupBox {
    font-weight: 600;
    border: 1px solid #d8dde6;
    border-radius: 8px;
    margin-top: 10px;
    padding: 12px 12px 10px 12px;
    background-color: #ffffff;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
    color: #1f2937;
}
QFrame#UpdateBanner {
    border: 1px solid #d8dde6;
    border-radius: 8px;
    background-color: #ffffff;
    padding: 6px 10px;
}
QFrame#UpdateBanner[state="updated"] {
    border: 1px solid #f59e0b;
    background-color: #fffbeb;
}
QFrame#UpdateBanner[state="error"] {
    border: 1px solid #ef4444;
    background-color: #fef2f2;
}
QPushButton#PrimaryBtn {
    background-color: #2563eb;
    color: #ffffff;
    font-weight: 600;
    border: none;
    border-radius: 6px;
    padding: 8px 20px;
    min-height: 20px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1d4ed8;
}
QPushButton#PrimaryBtn:disabled {
    background-color: #93c5fd;
}
QPushButton#CancelBtn {
    background-color: #dc2626;
    color: #ffffff;
    font-weight: 600;
    border: none;
    border-radius: 6px;
    padding: 8px 20px;
    min-height: 20px;
}
QPushButton#CancelBtn:hover {
    background-color: #b91c1c;
}
QPushButton#SecondaryBtn {
    background-color: #ffffff;
    color: #1f2937;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 7px 14px;
}
QPushButton#SecondaryBtn:hover {
    background-color: #f1f5f9;
}
QPushButton#UpdateAvailableBtn {
    background-color: #f59e0b;
    color: #ffffff;
    font-weight: 600;
    border: none;
    border-radius: 6px;
    padding: 7px 14px;
}
QPushButton#UpdateAvailableBtn:hover {
    background-color: #d97706;
}
QProgressBar {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    text-align: center;
    background-color: #ffffff;
    height: 22px;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 5px;
}
QPlainTextEdit#LogView {
    background-color: #0f172a;
    color: #e2e8f0;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 6px;
}
"""


class MainWindow(QMainWindow):
    """Primary desktop window."""

    def __init__(
        self,
        service: EndfieldService | None = None,
        updater: GitHubUpdater | None = None,
    ) -> None:
        super().__init__()
        self._service = service or EndfieldService()
        self._updater = updater or GitHubUpdater()
        self._sync_worker: SyncWorker | None = None
        self._download_worker: DownloadWorker | None = None
        self._update_check_worker: UpdateCheckWorker | None = None
        self._update_download_worker: UpdateDownloadWorker | None = None
        self._update_check_silent: bool = False
        self._available_release: ReleaseInfo | None = None
        self._ffmpeg_ok = is_ffmpeg_available()

        self.setWindowTitle(f"《明日方舟：终末地》官网干员资源提取工具 v{APP_VERSION}")
        self.resize(1040, 760)
        self.setMinimumSize(860, 640)
        self.setStyleSheet(APP_STYLESHEET)

        self._build_ui()
        self._connect_signals()
        self._load_initial_cache()

        # Kick off non-blocking background website sync and silent app update check
        QTimer.singleShot(150, self.start_sync)
        QTimer.singleShot(400, lambda: self.start_update_check(silent=True))

    def _build_ui(self) -> None:
        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setCentralWidget(scroll_area)

        central = QWidget()
        scroll_area.setWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # --- Top Update Banner ---
        self.banner_frame = QFrame()
        self.banner_frame.setObjectName("UpdateBanner")
        self.banner_frame.setProperty("state", "normal")
        banner_layout = QHBoxLayout(self.banner_frame)
        banner_layout.setContentsMargins(10, 6, 10, 6)

        self.banner_label = QLabel("正在准备检测官网干员数据...")
        self.banner_label.setWordWrap(True)
        banner_layout.addWidget(self.banner_label, stretch=1)

        self.refresh_btn = QPushButton("刷新官网数据")
        self.refresh_btn.setObjectName("SecondaryBtn")
        banner_layout.addWidget(self.refresh_btn)

        self.update_btn = QPushButton("检查更新")
        self.update_btn.setObjectName("SecondaryBtn")
        self.update_btn.setToolTip(f"当前版本 v{APP_VERSION}，点击查询 GitHub 最新安装包并一键更新")
        banner_layout.addWidget(self.update_btn)

        root.addWidget(self.banner_frame)

        # --- Middle Two-Column Area ---
        mid_row = QHBoxLayout()
        mid_row.setSpacing(12)

        # Left Card: Operator & Skin Selection
        left_group = QGroupBox("1. 干员与外观选择")
        left_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        left_layout = QVBoxLayout(left_group)
        left_layout.setContentsMargins(12, 16, 12, 12)
        left_layout.setSpacing(10)

        left_layout.addWidget(QLabel("目标干员（支持中/英文搜索过滤）："))
        self.operator_combo = SearchableOperatorComboBox()
        left_layout.addWidget(self.operator_combo)

        self.operator_meta_label = QLabel("尚未加载干员信息")
        self.operator_meta_label.setStyleSheet("color: #475569; font-size: 12px;")
        left_layout.addWidget(self.operator_meta_label)

        left_layout.addWidget(QLabel("外观 / 时装："))
        self.skin_combo = QComboBox()
        left_layout.addWidget(self.skin_combo)

        self.availability_label = QLabel("")
        self.availability_label.setWordWrap(True)
        self.availability_label.setMinimumHeight(46)
        self.availability_label.setStyleSheet(
            "color: #334155; background-color: #f8fafc; "
            "border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px; font-size: 12px;"
        )
        left_layout.addWidget(self.availability_label)
        left_layout.addStretch(1)

        # Right Card: Asset Type Checkboxes
        right_group = QGroupBox("2. 选择要下载的资源")
        right_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        right_layout = QVBoxLayout(right_group)
        right_layout.setContentsMargins(12, 16, 12, 12)
        right_layout.setSpacing(10)

        self.chk_illust = QCheckBox("静态立绘（高清 PNG 原图）")
        self.chk_illust.setChecked(True)
        right_layout.addWidget(self.chk_illust)

        self.chk_video_3d = QCheckBox("3D 立绘视频（3840×1080 MP4，含 enter/idle）")
        self.chk_video_3d.setChecked(True)
        right_layout.addWidget(self.chk_video_3d)

        self.chk_transparent = QCheckBox("同时合成透明视频（1920×1080 VP9 .webm）")
        self.chk_transparent.setChecked(False)
        self.chk_transparent.setStyleSheet("margin-left: 20px;")
        if not self._ffmpeg_ok:
            self.chk_transparent.setEnabled(False)
            self.chk_transparent.setToolTip("未检测到内置或系统 FFmpeg，暂不可用。")
        else:
            self.chk_transparent.setToolTip("使用内置 FFmpeg 将左右分屏合成为带 Alpha 通道的透明 WebM，编码需数秒至数十秒。")
        right_layout.addWidget(self.chk_transparent)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #e2e8f0;")
        right_layout.addWidget(sep)

        self.chk_portrait = QCheckBox("半身像（portrait，仅默认外观）")
        self.chk_portrait.setChecked(False)
        right_layout.addWidget(self.chk_portrait)

        self.chk_avatar = QCheckBox("头像（avatar 120×120，仅默认外观）")
        self.chk_avatar.setChecked(False)
        right_layout.addWidget(self.chk_avatar)

        right_layout.addStretch(1)

        mid_row.addWidget(left_group, stretch=11)
        mid_row.addWidget(right_group, stretch=10)
        root.addLayout(mid_row)

        # --- Action & Progress Row ---
        action_row = QHBoxLayout()
        action_row.setSpacing(10)

        self.download_btn = QPushButton("开始下载")
        self.download_btn.setObjectName("PrimaryBtn")
        action_row.addWidget(self.download_btn)

        self.open_output_btn = QPushButton("打开 output 文件夹")
        self.open_output_btn.setObjectName("SecondaryBtn")
        action_row.addWidget(self.open_output_btn)

        action_row.addStretch(1)

        self.progress_text = QLabel("就绪")
        self.progress_text.setStyleSheet("color: #475569;")
        action_row.addWidget(self.progress_text)

        root.addLayout(action_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        root.addWidget(self.progress_bar)

        # --- Log Area ---
        log_header = QHBoxLayout()
        log_header.addWidget(QLabel("运行日志："))
        log_header.addStretch(1)
        self.clear_log_btn = QPushButton("清空日志")
        self.clear_log_btn.setObjectName("SecondaryBtn")
        log_header.addWidget(self.clear_log_btn)
        root.addLayout(log_header)

        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("LogView")
        self.log_view.setReadOnly(True)
        mono = QFont("Consolas", 9)
        self.log_view.setFont(mono)
        self.log_view.setMinimumHeight(150)
        root.addWidget(self.log_view, stretch=1)

        self.statusBar().showMessage(f"当前版本：v{APP_VERSION}  |  输出目录：{get_output_dir()}")

    def _connect_signals(self) -> None:
        self.refresh_btn.clicked.connect(self.start_sync)
        self.update_btn.clicked.connect(lambda: self.start_update_check(silent=False))
        self.operator_combo.operator_selected.connect(self._on_operator_changed)
        self.skin_combo.currentIndexChanged.connect(self._update_availability_hint)
        self.chk_video_3d.toggled.connect(self._on_video_3d_toggled)
        self.download_btn.clicked.connect(self._on_download_button_clicked)
        self.open_output_btn.clicked.connect(self._open_output_folder)
        self.clear_log_btn.clicked.connect(self.log_view.clear)

    def _load_initial_cache(self) -> None:
        cached = self._service.load_cached_operators()
        if cached:
            self.operator_combo.set_operators(cached)
            self._append_log(f"已从本地缓存加载 {len(cached)} 名干员，正在后台核对官网更新...")
        else:
            self._append_log("未检测到本地缓存，正在首次拉取官网干员数据...")

    def _set_banner(self, text: str, state: str = "normal") -> None:
        self.banner_label.setText(text)
        self.banner_frame.setProperty("state", state)
        self.banner_frame.style().unpolish(self.banner_frame)
        self.banner_frame.style().polish(self.banner_frame)

    def _append_log(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.log_view.appendPlainText(f"[{ts}] {message}")
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    # ------------------------------------------------------------------
    # Sync workflow
    # ------------------------------------------------------------------
    def start_sync(self) -> None:
        if self._sync_worker is not None and self._sync_worker.isRunning():
            return
        self.refresh_btn.setEnabled(False)
        self._set_banner("正在连接官网检测最新干员与时装...", "normal")

        worker = SyncWorker(self._service, self)
        worker.status_changed.connect(self._on_sync_status)
        worker.sync_finished.connect(self._on_sync_finished)
        worker.sync_failed.connect(self._on_sync_failed)
        worker.finished.connect(self._on_sync_thread_done)
        self._sync_worker = worker
        worker.start()

    def _on_sync_status(self, msg: str) -> None:
        self._set_banner(msg, "normal")

    def _on_sync_finished(self, result: SyncResult) -> None:
        current_op = self.operator_combo.current_operator()
        keep_key = current_op.key if current_op else None
        self.operator_combo.set_operators(result.operators, keep_key=keep_key)

        diff = result.diff
        summary = diff.summary_text()
        total_skins = sum(len(op.skins) for op in result.operators)

        if diff.has_updates:
            self._set_banner(f"★ {summary}（当前共 {len(result.operators)} 名干员 / {total_skins} 套时装）", "updated")
            self._append_log(f"官网更新检测：{summary}")
        else:
            self._set_banner(f"{summary}（当前共 {len(result.operators)} 名干员 / {total_skins} 套时装）", "normal")
            self._append_log(f"同步完成：共 {len(result.operators)} 名干员、{total_skins} 套时装。")

    def _on_sync_failed(self, err: str) -> None:
        has_cache = self.operator_combo.count() > 0
        hint = "（已保留本地缓存供离线/重试使用）" if has_cache else "（请检查网络后点击右侧刷新重试）"
        self._set_banner(f"官网同步失败：{err} {hint}", "error")
        self._append_log(f"[错误] 官网同步失败：{err}")

    def _on_sync_thread_done(self) -> None:
        self.refresh_btn.setEnabled(True)

    # ------------------------------------------------------------------
    # Operator / Skin UI linkage
    # ------------------------------------------------------------------
    def _on_operator_changed(self, op: OperatorInfo | None) -> None:
        self.skin_combo.blockSignals(True)
        self.skin_combo.clear()

        if op is None:
            self.operator_meta_label.setText("未选中有效干员")
            self.skin_combo.setEnabled(False)
            self.availability_label.setText("")
            self.skin_combo.blockSignals(False)
            return

        meta_parts = [f"ID: {op.key}"]
        if op.rarity:
            meta_parts.append(f"{op.rarity}★")
        if op.prof:
            meta_parts.append(op.prof)
        if op.elem:
            meta_parts.append(op.elem)
        self.operator_meta_label.setText(" · ".join(meta_parts))

        self.skin_combo.addItem("默认外观", userData="default")
        if op.skins:
            for sk in op.skins:
                self.skin_combo.addItem(f"时装：{sk.name}", userData=sk.key)
            self.skin_combo.addItem(f"全部外观（默认 + {len(op.skins)} 套时装）", userData="all")
            self.skin_combo.setEnabled(True)
        else:
            self.skin_combo.setEnabled(False)

        self.skin_combo.setCurrentIndex(0)
        self.skin_combo.blockSignals(False)
        self._update_availability_hint()

    def _update_availability_hint(self) -> None:
        op = self.operator_combo.current_operator()
        if op is None:
            self.availability_label.setText("")
            return

        mode = self.skin_combo.currentData()
        if mode == "default":
            items = []
            if op.illust_url:
                items.append("静态立绘")
            vids = [v for v, u in (("enter", op.video_enter_url), ("idle", op.video_idle_url)) if u]
            if vids:
                items.append(f"3D视频 ({'/'.join(vids)})")
            if op.portrait_url:
                items.append("半身像")
            if op.avatar_url:
                items.append("头像")
            self.availability_label.setText("当前外观可用资源：" + ("、".join(items) or "无"))
        elif mode == "all":
            self.availability_label.setText(
                f"将下载「默认外观」及全部 {len(op.skins)} 套时装的对应资源（缺失项会自动跳过）。"
            )
        else:
            sk = next((s for s in op.skins if s.key == mode), None)
            if sk is None:
                self.availability_label.setText("")
                return
            items = []
            if sk.illust_url:
                items.append("静态立绘")
            vids = [v for v, u in (("enter", sk.video_enter_url), ("idle", sk.video_idle_url)) if u]
            if vids:
                items.append(f"3D视频 (仅 {'/'.join(vids)})" if len(vids) == 1 else f"3D视频 ({'/'.join(vids)})")
            self.availability_label.setText("当前时装可用资源：" + ("、".join(items) or "无"))

    def _on_video_3d_toggled(self, checked: bool) -> None:
        if not self._ffmpeg_ok:
            self.chk_transparent.setEnabled(False)
            self.chk_transparent.setChecked(False)
            return
        self.chk_transparent.setEnabled(checked)
        if not checked:
            self.chk_transparent.setChecked(False)

    # ------------------------------------------------------------------
    # Download workflow
    # ------------------------------------------------------------------
    def _on_download_button_clicked(self) -> None:
        # If currently downloading, treat click as cancel
        if self._download_worker is not None and self._download_worker.isRunning():
            self._download_worker.request_cancel()
            self.download_btn.setEnabled(False)
            self.progress_text.setText("正在取消...")
            self._append_log("正在请求取消当前下载任务...")
            return

        op = self.operator_combo.current_operator()
        if op is None:
            QMessageBox.warning(self, "提示", "请先等待干员列表加载完成并选择一名干员。")
            return

        options = DownloadOptions(
            include_illust=self.chk_illust.isChecked(),
            include_video_3d=self.chk_video_3d.isChecked(),
            include_portrait=self.chk_portrait.isChecked(),
            include_avatar=self.chk_avatar.isChecked(),
            synthesize_transparent_video=self.chk_transparent.isChecked() and self.chk_video_3d.isChecked(),
        )
        if not (options.include_illust or options.include_video_3d or options.include_portrait or options.include_avatar):
            QMessageBox.warning(self, "提示", "请至少勾选一项要下载的资源。")
            return

        appearance_mode = self.skin_combo.currentData() or "default"
        self._set_downloading_state(True)
        self.progress_bar.setValue(0)
        self.progress_text.setText("准备下载...")
        self._append_log(
            f"开始下载：{op.display_label} | 外观={self.skin_combo.currentText()}"
            + (" | 启用透明视频合成" if options.synthesize_transparent_video else "")
        )

        worker = DownloadWorker(self._service, op, appearance_mode, options, self)
        worker.log_message.connect(self._append_log)
        worker.progress_updated.connect(self._on_download_progress)
        worker.download_finished.connect(self._on_download_finished)
        worker.download_failed.connect(self._on_download_failed)
        worker.finished.connect(lambda: self._set_downloading_state(False))
        self._download_worker = worker
        worker.start()

    def _set_downloading_state(self, running: bool) -> None:
        self.operator_combo.setEnabled(not running)
        if running:
            self.skin_combo.setEnabled(False)
        else:
            op = self.operator_combo.current_operator()
            self.skin_combo.setEnabled(bool(op and op.skins))

        self.chk_illust.setEnabled(not running)
        self.chk_video_3d.setEnabled(not running)
        self.chk_portrait.setEnabled(not running)
        self.chk_avatar.setEnabled(not running)
        self.chk_transparent.setEnabled(not running and self._ffmpeg_ok and self.chk_video_3d.isChecked())
        self.refresh_btn.setEnabled(not running)
        self.update_btn.setEnabled(not running)

        if running:
            self.download_btn.setText("取消下载")
            self.download_btn.setObjectName("CancelBtn")
        else:
            self.download_btn.setText("开始下载")
            self.download_btn.setObjectName("PrimaryBtn")
        self.download_btn.setEnabled(True)
        self.download_btn.style().unpolish(self.download_btn)
        self.download_btn.style().polish(self.download_btn)

    def _on_download_progress(
        self,
        idx: int,
        total: int,
        filename: str,
        done_bytes: int,
        total_bytes: int,
    ) -> None:
        file_frac = (done_bytes / total_bytes) if total_bytes > 0 else 0.0
        overall_pct = int(((idx - 1 + file_frac) / max(total, 1)) * 100)
        self.progress_bar.setValue(min(100, max(0, overall_pct)))
        file_pct = int(file_frac * 100)
        self.progress_text.setText(f"[{idx}/{total}] {filename} ({file_pct}%)")

    def _on_download_finished(self, results: list[TaskResult]) -> None:
        if not results:
            self.progress_text.setText("无可下载项")
            return

        downloaded = sum(1 for r in results if r.status == "downloaded")
        skipped = sum(1 for r in results if r.status == "skipped")
        failed = sum(1 for r in results if r.status == "failed")
        trans = sum(1 for r in results if r.transparent_video_path is not None)

        if failed == 0:
            self.progress_bar.setValue(100)
        summary = f"完成：新下载 {downloaded}，跳过 {skipped}，失败 {failed}" + (f"，透明合成 {trans}" if trans else "")
        self.progress_text.setText(summary)
        self._append_log(f"任务结束 — {summary}")

    def _on_download_failed(self, err: str) -> None:
        self.progress_text.setText("下载出错")
        self._append_log(f"[错误] 下载异常：{err}")
        QMessageBox.critical(self, "下载出错", f"下载过程中发生异常：\n{err}")

    def _open_output_folder(self) -> None:
        out = get_output_dir()
        try:
            os.startfile(str(out))
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", f"无法打开输出目录：{out}\n{exc}")

    # ------------------------------------------------------------------
    # Self-update workflow (GitHub Releases)
    # ------------------------------------------------------------------
    def _set_update_btn_style(self, available_tag: str | None = None) -> None:
        if available_tag:
            self.update_btn.setText(f"发现新版本 {available_tag}")
            self.update_btn.setObjectName("UpdateAvailableBtn")
        else:
            self.update_btn.setText("检查更新")
            self.update_btn.setObjectName("SecondaryBtn")
        self.update_btn.style().unpolish(self.update_btn)
        self.update_btn.style().polish(self.update_btn)

    def start_update_check(self, silent: bool = False) -> None:
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            return
        if self._update_download_worker is not None and self._update_download_worker.isRunning():
            return
        if self._download_worker is not None and self._download_worker.isRunning():
            if not silent:
                QMessageBox.information(self, "提示", "请先等待当前资源下载完成或取消后再检查更新。")
            return

        self._update_check_silent = silent
        if not silent:
            self.update_btn.setEnabled(False)
            self.update_btn.setText("检查中...")
            self._append_log(f"正在查询 GitHub 最新发布版本（当前 v{APP_VERSION}）...")

        worker = UpdateCheckWorker(self._updater, self)
        worker.check_finished.connect(self._on_update_check_finished)
        worker.check_failed.connect(self._on_update_check_failed)
        worker.finished.connect(self._on_update_check_thread_done)
        self._update_check_worker = worker
        worker.start()

    def _on_update_check_thread_done(self) -> None:
        if self._update_download_worker is None or not self._update_download_worker.isRunning():
            self.update_btn.setEnabled(True)
            if self._available_release and self._available_release.is_newer_than_current:
                self._set_update_btn_style(self._available_release.tag_name)
            else:
                self._set_update_btn_style(None)

    def _on_update_check_failed(self, err: str) -> None:
        self._append_log(f"[提示] 检查软件更新失败：{err}")
        if not self._update_check_silent:
            QMessageBox.warning(self, "检查更新失败", f"无法获取最新版本信息：\n{err}")

    def _on_update_check_finished(self, release: ReleaseInfo) -> None:
        if not release.is_newer_than_current:
            self._available_release = None
            self._set_update_btn_style(None)
            self._append_log(f"软件版本检查完成：当前 v{APP_VERSION} 已是最新（GitHub 最新 {release.tag_name}）。")
            if not self._update_check_silent:
                QMessageBox.information(
                    self,
                    "检查更新",
                    f"当前已是最新版本（v{APP_VERSION}）。\nGitHub 最新版本：{release.tag_name}",
                )
            return

        self._available_release = release
        self._set_update_btn_style(release.tag_name)

        size_str = f"{release.asset_size / 1024 / 1024:.2f} MB" if release.asset_size > 0 else "未知大小"
        notes_preview = (release.body or "无更新说明").strip()
        if len(notes_preview) > 400:
            notes_preview = notes_preview[:400] + "\n..."

        self._append_log(f"发现软件新版本：{release.tag_name}（{size_str}）")

        if not release.download_url:
            if not self._update_check_silent:
                QMessageBox.information(
                    self,
                    "发现新版本",
                    f"发现新版本 {release.tag_name}，但该 Release 未附带 .exe 安装包。\n"
                    f"请前往发布页查看：\n{release.html_url}",
                )
            return

        reply = QMessageBox.question(
            self,
            "发现新版本",
            f"发现新版本：{release.tag_name}（当前 v{APP_VERSION}）\n"
            f"安装包大小：{size_str}\n\n"
            f"更新说明：\n{notes_preview}\n\n"
            "是否立即下载并自动重启更新到新版本？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        if not getattr(sys, "frozen", False):
            QMessageBox.information(
                self,
                "源码运行模式提示",
                "当前正以源码模式（python main.py）运行，不支持覆盖替换可执行文件。\n"
                "打包为 .exe 运行后，点击更新即可自动下载覆盖并重启。\n\n"
                f"发布页：{release.html_url}",
            )
            return

        self._start_update_download(release)

    def _start_update_download(self, release: ReleaseInfo) -> None:
        current_exe = Path(sys.executable).resolve()
        staged_exe = current_exe.with_name(f"{current_exe.name}.new")

        self._set_downloading_state(True)
        self.download_btn.setEnabled(False)
        self.update_btn.setEnabled(False)
        self.update_btn.setText("更新中...")
        self.progress_bar.setValue(0)
        self.progress_text.setText(f"正在下载更新 {release.tag_name} ...")

        worker = UpdateDownloadWorker(self._updater, release, staged_exe, self)
        worker.log_message.connect(self._append_log)
        worker.progress_updated.connect(self._on_update_download_progress)
        worker.download_finished.connect(
            lambda new_path: self._on_update_download_finished(current_exe, new_path)
        )
        worker.download_failed.connect(self._on_update_download_failed)
        self._update_download_worker = worker
        worker.start()

    def _on_update_download_progress(self, done_bytes: int, total_bytes: int) -> None:
        if total_bytes > 0:
            pct = int(done_bytes * 100 / total_bytes)
            self.progress_bar.setValue(min(100, max(0, pct)))
            self.progress_text.setText(
                f"正在下载更新：{done_bytes / 1024 / 1024:.1f} / {total_bytes / 1024 / 1024:.1f} MB ({pct}%)"
            )

    def _on_update_download_finished(self, current_exe: Path, new_exe: Path) -> None:
        self.progress_bar.setValue(100)
        self.progress_text.setText("下载完成，正在替换并重启...")
        self._append_log("更新包校验通过，即将关闭当前窗口并自动启动新版本...")
        try:
            launch_replace_and_restart(current_exe=current_exe, new_exe=new_exe, pid=os.getpid())
        except Exception as exc:
            self._set_downloading_state(False)
            self.update_btn.setText("检查更新")
            self._append_log(f"[错误] 启动自动更新脚本失败：{exc}")
            QMessageBox.critical(self, "更新失败", f"无法启动自动替换脚本：\n{exc}")
            return

        QApplication.quit()

    def _on_update_download_failed(self, err: str) -> None:
        self._set_downloading_state(False)
        self.update_btn.setText("检查更新")
        self.progress_text.setText("更新失败")
        self._append_log(f"[错误] 更新下载失败：{err}")
        QMessageBox.critical(self, "更新失败", f"下载新版本失败：\n{err}")

    def closeEvent(self, event) -> None:
        if self._download_worker is not None and self._download_worker.isRunning():
            self._download_worker.request_cancel()
            self._download_worker.wait(3000)
        if self._update_download_worker is not None and self._update_download_worker.isRunning():
            self._update_download_worker.request_cancel()
            self._update_download_worker.wait(3000)
        if self._update_check_worker is not None and self._update_check_worker.isRunning():
            self._update_check_worker.wait(3000)
        if self._sync_worker is not None and self._sync_worker.isRunning():
            self._sync_worker.wait(3000)
        super().closeEvent(event)
