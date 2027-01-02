"""Main desktop window for Arknights: Endfield Operator Asset Downloader."""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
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
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.downloader import (
    DownloadOptions,
    SelectionItem,
    TaskResult,
    summarize_video_availability,
)
from core.paths import get_contour_bg_path, get_output_dir
from core.service import EndfieldService, SyncResult
from core.updater import GitHubUpdater, ReleaseInfo, launch_replace_and_restart
from core.version import APP_VERSION
from core.video_processor import is_ffmpeg_available
from gui.widgets import OperatorPoolWidget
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
QFrame#SubPanel {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 8px;
}
QPushButton#FilterBtn {
    background-color: #f8fafc;
    color: #334155;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#FilterBtn:hover {
    background-color: #e2e8f0;
}
QPushButton#FilterBtn:checked {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #1d4ed8;
    font-weight: 600;
}
QPushButton#SmallBtn {
    background-color: #ffffff;
    color: #334155;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    padding: 4px 10px;
    font-size: 12px;
}
QPushButton#SmallBtn:hover {
    background-color: #f1f5f9;
}
QScrollArea#PoolScroll {
    background-color: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
}
QPushButton#OperatorTile {
    background-color: #ffffff;
    color: #1f2937;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 6px 8px;
    text-align: left;
    font-size: 12px;
}
QPushButton#OperatorTile:hover {
    border: 1px solid #60a5fa;
    background-color: #eff6ff;
}
QPushButton#OperatorTile:checked {
    background-color: #dbeafe;
    border: 2px solid #2563eb;
    color: #1e3a8a;
    font-weight: 600;
}
QToolButton#BgThumbBtn {
    background-color: #ffffff;
    color: #334155;
    border: 1px solid #cbd5e1;
    border-radius: 8px;
    padding: 8px 8px 6px 8px;
    font-size: 12px;
}
QToolButton#BgThumbBtn:hover {
    border: 1px solid #60a5fa;
    background-color: #eff6ff;
}
QToolButton#BgThumbBtn:checked {
    background-color: #dbeafe;
    border: 2px solid #2563eb;
    color: #1e3a8a;
    font-weight: 600;
}
QToolButton#BgThumbBtn:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
    border: 1px solid #e2e8f0;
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
        self._current_download_has_synthesis: bool = False
        self._ffmpeg_ok = is_ffmpeg_available()

        self.setWindowTitle(f"《明日方舟：终末地》官网干员资源提取工具 v{APP_VERSION}")
        self.resize(1140, 820)
        self.setMinimumSize(940, 680)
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

        # Left Card: Multi-dimensional Filter + Multi-select Operator Pool
        left_group = QGroupBox("1. 干员多维筛选与角色池（多选，点击含时装干员可勾选外观）")
        left_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        left_layout = QVBoxLayout(left_group)
        left_layout.setContentsMargins(12, 16, 12, 12)
        self.operator_pool = OperatorPoolWidget()
        left_layout.addWidget(self.operator_pool)

        # Right Column: Section 2 (Assets) + Section 3 (Background) stacked vertically
        right_col = QVBoxLayout()
        right_col.setSpacing(10)

        # Right Card 1: Asset Type Checkboxes
        right_group = QGroupBox("2. 选择要下载的资源")
        right_group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        right_group.setMinimumWidth(340)
        right_layout = QVBoxLayout(right_group)
        right_layout.setContentsMargins(12, 16, 12, 12)
        right_layout.setSpacing(9)

        self.chk_illust = QCheckBox("静态立绘（高清 PNG 原图）")
        self.chk_illust.setChecked(True)
        right_layout.addWidget(self.chk_illust)

        # 3D Video: single top-level item with enter/idle sub-items directly below (no outer box)
        self.chk_video_3d = QCheckBox("3D 立绘视频")
        self.chk_video_3d.setChecked(True)
        right_layout.addWidget(self.chk_video_3d)

        seg_row = QHBoxLayout()
        seg_row.setContentsMargins(22, 0, 0, 0)
        seg_row.setSpacing(16)
        self.chk_video_enter = QCheckBox("下载 enter")
        self.chk_video_enter.setChecked(True)
        self.chk_video_idle = QCheckBox("下载 idle")
        self.chk_video_idle.setChecked(True)
        seg_row.addWidget(self.chk_video_enter)
        seg_row.addWidget(self.chk_video_idle)
        seg_row.addStretch(1)
        right_layout.addLayout(seg_row)

        self.video_hint_label = QLabel("若所选外观不含某段 3D 视频将自动置灰。")
        self.video_hint_label.setWordWrap(True)
        self.video_hint_label.setStyleSheet("color: #64748b; font-size: 11px; margin-left: 22px;")
        right_layout.addWidget(self.video_hint_label)

        # Sub-panel for 3D video output formats (visible only when enter or idle is checked)
        self.video_format_panel = QFrame()
        self.video_format_panel.setObjectName("SubPanel")
        fmt_layout = QVBoxLayout(self.video_format_panel)
        fmt_layout.setContentsMargins(10, 8, 10, 10)
        fmt_layout.setSpacing(8)

        fmt_title = QLabel("3D 视频输出格式（可多选）：")
        fmt_title.setStyleSheet("font-weight: 600; color: #1e293b;")
        fmt_layout.addWidget(fmt_title)

        self.chk_video_transparent_only = QCheckBox("下载已合成的视频（见下方背景选择）")
        if not self._ffmpeg_ok:
            self.chk_video_transparent_only.setChecked(False)
            self.chk_video_transparent_only.setEnabled(False)
            self.chk_video_transparent_only.setToolTip("未检测到内置或系统 FFmpeg，暂不可用。")
        else:
            self.chk_video_transparent_only.setChecked(True)
            self.chk_video_transparent_only.setToolTip(
                "在本地使用内置 FFmpeg 按下方「3. 选择背景」合成视频；\n"
                "若未同时勾选下一项，合成完成后会自动删除原分屏 MP4。"
            )
        fmt_layout.addWidget(self.chk_video_transparent_only)

        self.chk_video_alpha_split = QCheckBox("下载带Alpha通道的左右两端视频")
        self.chk_video_alpha_split.setChecked(not self._ffmpeg_ok)
        self.chk_video_alpha_split.setToolTip("保留官网原始 3840×1080（左 RGB + 右 Alpha 遮罩）MP4 文件。")
        fmt_layout.addWidget(self.chk_video_alpha_split)

        right_layout.addWidget(self.video_format_panel)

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

        right_col.addWidget(right_group)

        # Right Card 2: Section 3 — Background Selection (Thumbnail Toggle Buttons)
        self.bg_group = QGroupBox("3. 选择背景（合成视频背景，可多选）")
        self.bg_group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.bg_group.setMinimumWidth(340)
        bg_layout = QVBoxLayout(self.bg_group)
        bg_layout.setContentsMargins(12, 16, 12, 12)
        bg_layout.setSpacing(8)

        bg_row = QHBoxLayout()
        bg_row.setSpacing(10)

        self.btn_bg_transparent = self._make_bg_thumb_button(
            text="透明背景\n(VP9 .webm)",
            icon=self._build_checkerboard_icon(124, 70),
            checked=True,
            tooltip="合成带 Alpha 透明通道的 1920×1080 VP9 .webm 视频",
        )
        bg_row.addWidget(self.btn_bg_transparent)

        contour_path = get_contour_bg_path()
        self.btn_bg_contour = self._make_bg_thumb_button(
            text="等高线\n(H.264 .mp4)",
            icon=self._build_contour_thumb_icon(contour_path, 124, 70),
            checked=False,
            tooltip="将 3D 角色合成在终末地灰白等高线背景上，输出 1920×1080 H.264 .mp4",
        )
        if contour_path is None:
            self.btn_bg_contour.setEnabled(False)
            self.btn_bg_contour.setToolTip("未找到等高线背景图文件。")
        bg_row.addWidget(self.btn_bg_contour)

        bg_layout.addLayout(bg_row)
        bg_layout.addStretch(1)

        right_col.addWidget(self.bg_group)

        mid_row.addWidget(left_group, stretch=14)
        mid_row.addLayout(right_col, stretch=9)
        root.addLayout(mid_row, stretch=3)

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
        self.log_view.setMinimumHeight(140)
        root.addWidget(self.log_view, stretch=1)

        self.statusBar().showMessage(f"当前版本：v{APP_VERSION}  |  输出目录：{get_output_dir()}")

    def _connect_signals(self) -> None:
        self.refresh_btn.clicked.connect(self.start_sync)
        self.update_btn.clicked.connect(lambda: self.start_update_check(silent=False))
        self.operator_pool.selection_changed.connect(self._on_pool_selection_changed)
        self.chk_video_3d.toggled.connect(self._on_video_3d_toggled)
        self.chk_video_enter.toggled.connect(self._sync_video_format_enabled)
        self.chk_video_idle.toggled.connect(self._sync_video_format_enabled)
        self.chk_video_transparent_only.toggled.connect(self._sync_video_format_enabled)
        self.download_btn.clicked.connect(self._on_download_button_clicked)
        self.open_output_btn.clicked.connect(self._open_output_folder)
        self.clear_log_btn.clicked.connect(self.log_view.clear)

    @staticmethod
    def _make_bg_thumb_button(
        text: str,
        icon: QIcon,
        checked: bool,
        tooltip: str,
    ) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("BgThumbBtn")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        btn.setIcon(icon)
        btn.setIconSize(QSize(124, 70))
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        return btn

    @staticmethod
    def _build_checkerboard_icon(w: int, h: int) -> QIcon:
        pm = QPixmap(w, h)
        painter = QPainter(pm)
        cell = 10
        light = QColor("#ffffff")
        dark = QColor("#d4d8e0")
        for y in range(0, h, cell):
            for x in range(0, w, cell):
                color = light if ((x // cell) + (y // cell)) % 2 == 0 else dark
                painter.fillRect(x, y, cell, cell, color)
        painter.setPen(QColor("#cbd5e1"))
        painter.drawRect(0, 0, w - 1, h - 1)
        painter.end()
        return QIcon(pm)

    @staticmethod
    def _build_contour_thumb_icon(path: Path | None, w: int, h: int) -> QIcon:
        if path is not None and path.is_file():
            pm = QPixmap(str(path))
            if not pm.isNull():
                scaled = pm.scaled(
                    w,
                    h,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                return QIcon(scaled)
        pm = QPixmap(w, h)
        pm.fill(QColor("#e5e7eb"))
        return QIcon(pm)

    def _load_initial_cache(self) -> None:
        cached = self._service.load_cached_operators()
        if cached:
            self.operator_pool.set_operators(cached)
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
        self.operator_pool.set_operators(result.operators)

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
        has_cache = bool(self.operator_pool._operators)
        hint = "（已保留本地缓存供离线/重试使用）" if has_cache else "（请检查网络后点击右侧刷新重试）"
        self._set_banner(f"官网同步失败：{err} {hint}", "error")
        self._append_log(f"[错误] 官网同步失败：{err}")

    def _on_sync_thread_done(self) -> None:
        self.refresh_btn.setEnabled(True)

    # ------------------------------------------------------------------
    # Selection <-> 3D video availability linkage
    # ------------------------------------------------------------------
    def _on_video_3d_toggled(self, _checked: bool) -> None:
        self._on_pool_selection_changed(self.operator_pool.get_selections())

    def _on_pool_selection_changed(self, selections: list[SelectionItem]) -> None:
        video_master_on = self.chk_video_3d.isChecked()
        if not selections:
            self.chk_video_enter.setEnabled(video_master_on)
            self.chk_video_enter.setToolTip("")
            self.chk_video_idle.setEnabled(video_master_on)
            self.chk_video_idle.setToolTip("")
            self.video_hint_label.setText("若所选外观不含某段 3D 视频将自动置灰。")
            self._sync_video_format_enabled()
            return

        has_enter, has_idle = summarize_video_availability(selections)
        self.chk_video_enter.setEnabled(video_master_on and has_enter)
        self.chk_video_enter.setToolTip("" if has_enter else "当前所选干员/外观不含 enter 入场视频")
        self.chk_video_idle.setEnabled(video_master_on and has_idle)
        self.chk_video_idle.setToolTip("" if has_idle else "当前所选干员/外观不含 idle 待机视频")

        if has_enter and has_idle:
            self.video_hint_label.setText("当前所选资源包含 enter 与 idle 两段 3D 视频。")
        elif has_idle and not has_enter:
            self.video_hint_label.setText("当前所选外观不含 enter 视频，已自动置灰「下载 enter」。")
        elif has_enter and not has_idle:
            self.video_hint_label.setText("当前所选外观不含 idle 视频，已自动置灰「下载 idle」。")
        else:
            self.video_hint_label.setText("当前所选外观暂不含 3D 视频资源。")

        self._sync_video_format_enabled()

    def _sync_video_format_enabled(self) -> None:
        any_segment_active = self.chk_video_3d.isChecked() and (
            (self.chk_video_enter.isEnabled() and self.chk_video_enter.isChecked())
            or (self.chk_video_idle.isEnabled() and self.chk_video_idle.isChecked())
        )
        self.video_format_panel.setVisible(any_segment_active)
        self.chk_video_transparent_only.setEnabled(any_segment_active and self._ffmpeg_ok)
        self.chk_video_alpha_split.setEnabled(any_segment_active)

        synth_active = (
            any_segment_active
            and self.chk_video_transparent_only.isEnabled()
            and self.chk_video_transparent_only.isChecked()
        )
        self.bg_group.setEnabled(synth_active)
        if synth_active:
            self.btn_bg_contour.setEnabled(get_contour_bg_path() is not None)

    # ------------------------------------------------------------------
    # Download workflow
    # ------------------------------------------------------------------
    def _on_download_button_clicked(self) -> None:
        if self._download_worker is not None and self._download_worker.isRunning():
            self._download_worker.request_cancel()
            self.download_btn.setEnabled(False)
            self.progress_text.setText("正在取消...")
            self._append_log("正在请求取消当前下载任务...")
            return

        selections = self.operator_pool.get_selections()
        if not selections:
            QMessageBox.warning(self, "提示", "请先在左侧角色池中勾选至少一名干员。")
            return

        want_enter = self.chk_video_3d.isChecked() and self.chk_video_enter.isEnabled() and self.chk_video_enter.isChecked()
        want_idle = self.chk_video_3d.isChecked() and self.chk_video_idle.isEnabled() and self.chk_video_idle.isChecked()
        keep_alpha = self.chk_video_alpha_split.isEnabled() and self.chk_video_alpha_split.isChecked()
        synth_video = self.chk_video_transparent_only.isEnabled() and self.chk_video_transparent_only.isChecked()
        bg_trans = self.btn_bg_transparent.isChecked()
        bg_contour = self.btn_bg_contour.isEnabled() and self.btn_bg_contour.isChecked()

        if (want_enter or want_idle) and not (keep_alpha or synth_video):
            QMessageBox.warning(
                self,
                "提示",
                "您勾选了 3D 视频动画段，请至少勾选一种 3D 视频输出格式\n"
                "（「下载已合成的视频」或「下载带Alpha通道的左右两端视频」）。",
            )
            return

        if (want_enter or want_idle) and synth_video and not (bg_trans or bg_contour):
            QMessageBox.warning(
                self,
                "提示",
                "您勾选了「下载已合成的视频」，请至少在下方「3. 选择背景」中点选一种背景（透明背景或等高线）。",
            )
            return

        options = DownloadOptions(
            include_illust=self.chk_illust.isChecked(),
            include_video_enter=want_enter,
            include_video_idle=want_idle,
            keep_alpha_split_video=keep_alpha,
            synthesize_transparent_video=synth_video,
            bg_transparent=bg_trans,
            bg_contour=bg_contour,
            include_portrait=self.chk_portrait.isChecked(),
            include_avatar=self.chk_avatar.isChecked(),
        )
        if not (
            options.include_illust
            or options.needs_any_video
            or options.include_portrait
            or options.include_avatar
        ):
            QMessageBox.warning(self, "提示", "请至少勾选一项要下载的资源。")
            return

        self._current_download_has_synthesis = options.needs_synthesized_video and options.needs_any_video
        self._set_downloading_state(True)
        self.progress_bar.setValue(0)
        self.progress_text.setText("准备下载...")

        op_names = "、".join(s.operator.name for s in selections[:5])
        if len(selections) > 5:
            op_names += f" 等共 {len(selections)} 名"
        bg_tags = []
        if options.needs_synthesized_video:
            if options.bg_transparent:
                bg_tags.append("透明.webm")
            if options.bg_contour:
                bg_tags.append("等高线.mp4")
        mode_note = ""
        if bg_tags:
            mode_note = f" | 合成({'+'.join(bg_tags)})"
            if options.delete_raw_video_after_synthesis:
                mode_note += "（合成后删除原分屏）"
            else:
                mode_note += " + 保留原分屏"
        self._append_log(f"开始下载：{op_names}{mode_note}")

        worker = DownloadWorker(self._service, selections, options, self)
        worker.log_message.connect(self._on_download_log)
        worker.progress_updated.connect(self._on_download_progress)
        worker.download_finished.connect(self._on_download_finished)
        worker.download_failed.connect(self._on_download_failed)
        worker.finished.connect(lambda: self._set_downloading_state(False))
        self._download_worker = worker
        worker.start()

    def _set_downloading_state(self, running: bool) -> None:
        self.operator_pool.set_controls_enabled(not running)
        self.chk_illust.setEnabled(not running)
        self.chk_portrait.setEnabled(not running)
        self.chk_avatar.setEnabled(not running)
        self.refresh_btn.setEnabled(not running)
        self.update_btn.setEnabled(not running)

        if running:
            self.chk_video_3d.setEnabled(False)
            self.chk_video_enter.setEnabled(False)
            self.chk_video_idle.setEnabled(False)
            self.chk_video_alpha_split.setEnabled(False)
            self.chk_video_transparent_only.setEnabled(False)
            self.bg_group.setEnabled(False)
            self.download_btn.setText("取消下载")
            self.download_btn.setObjectName("CancelBtn")
        else:
            self.chk_video_3d.setEnabled(True)
            self._on_pool_selection_changed(self.operator_pool.get_selections())
            self.download_btn.setText("开始下载")
            self.download_btn.setObjectName("PrimaryBtn")

        self.download_btn.setEnabled(True)
        self.download_btn.style().unpolish(self.download_btn)
        self.download_btn.style().polish(self.download_btn)

    def _on_download_log(self, message: str) -> None:
        self._append_log(message)
        if self._current_download_has_synthesis and message.startswith("正在合成"):
            self.progress_bar.setValue(98)
            self.progress_text.setText("正在合成视频，请勿关闭窗口...")

    def _on_download_progress(
        self,
        idx: int,
        total: int,
        filename: str,
        done_bytes: int,
        total_bytes: int,
    ) -> None:
        file_frac = (done_bytes / total_bytes) if total_bytes > 0 else 0.0
        max_pct = 98 if self._current_download_has_synthesis else 100
        overall_pct = int(((idx - 1 + file_frac) / max(total, 1)) * max_pct)
        self.progress_bar.setValue(min(max_pct, max(0, overall_pct)))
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
        contour = sum(1 for r in results if r.contour_video_path is not None)
        cleaned = sum(1 for r in results if r.raw_deleted)

        if failed == 0:
            self.progress_bar.setValue(100)
        parts = [f"新下载 {downloaded}", f"跳过 {skipped}", f"失败 {failed}"]
        if trans:
            parts.append(f"透明视频 {trans}")
        if contour:
            parts.append(f"等高线视频 {contour}")
        if cleaned:
            parts.append(f"已删原分屏 {cleaned}")
        summary = "完成：" + "，".join(parts)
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
            self._set_update_btn_style(
                self._available_release.tag_name if self._available_release else None
            )
            self._append_log(f"[错误] 启动自动更新脚本失败：{exc}")
            QMessageBox.critical(self, "更新失败", f"无法启动自动替换脚本：\n{exc}")
            return

        QApplication.quit()

    def _on_update_download_failed(self, err: str) -> None:
        self._set_downloading_state(False)
        self._set_update_btn_style(
            self._available_release.tag_name if self._available_release else None
        )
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
