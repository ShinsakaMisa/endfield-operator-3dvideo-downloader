"""Reusable PySide6 widgets: multi-dimensional filter bar, multi-select operator pool, and skin sub-option dialog."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.downloader import SelectionItem
from core.models import OperatorInfo
from core.paths import get_asset_icon_path

RARITY_ITEMS: list[tuple[int, str]] = [
    (6, "⭐6"),
    (5, "⭐5"),
    (4, "⭐4"),
]

PROF_ITEMS: list[tuple[str, str, str]] = [
    ("guard", "近卫", "prof_guard.jpg"),
    ("vanguard", "先锋", "prof_vanguard.jpg"),
    ("assault", "突击", "prof_assault.jpg"),
    ("caster", "术师", "prof_caster.jpg"),
    ("shielder", "重装", "prof_shielder.jpg"),
    ("support", "辅助", "prof_support.jpg"),
]

ELEM_ITEMS: list[tuple[str, str, str]] = [
    ("physic", "物理", "ele_physic.jpg"),
    ("fire", "灼热", "ele_fire.jpg"),
    ("electric", "电磁", "ele_electric.jpg"),
    ("ice", "寒冷", "ele_ice.jpg"),
    ("nature", "自然", "ele_nature.jpg"),
]

PROF_LABEL_MAP = {k: label for k, label, _ in PROF_ITEMS}
ELEM_LABEL_MAP = {k: label for k, label, _ in ELEM_ITEMS}


def _load_icon(filename: str) -> QIcon:
    path = get_asset_icon_path(filename)
    if path is not None:
        return QIcon(str(path))
    return QIcon()


class SkinSelectionDialog(QDialog):
    """Popup sub-option dialog for selecting appearances/skins of a skin-bearing operator."""

    def __init__(
        self,
        operator: OperatorInfo,
        current_default: bool = True,
        current_skin_keys: list[str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.operator = operator
        self.setWindowTitle(f"选择外观 — {operator.name}")
        self.setMinimumWidth(340)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        tip = QLabel(f"干员「{operator.name}」包含额外外观/时装，请勾选需要下载的外观：")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        vids_default = [
            v for v, u in (("enter", operator.video_enter_url), ("idle", operator.video_idle_url)) if u
        ]
        self.chk_default = QCheckBox(f"默认外观（3D: {'/'.join(vids_default) or '无'}）")
        self.chk_default.setChecked(current_default)
        layout.addWidget(self.chk_default)

        selected_set = set(current_skin_keys or [])
        self.skin_checkboxes: list[tuple[str, QCheckBox]] = []
        for sk in operator.skins:
            vids = [v for v, u in (("enter", sk.video_enter_url), ("idle", sk.video_idle_url)) if u]
            vid_hint = f"仅 {'/'.join(vids)}" if len(vids) == 1 else ("/".join(vids) or "无")
            chk = QCheckBox(f"时装：{sk.name}（3D: {vid_hint}）")
            chk.setChecked(sk.key in selected_set)
            layout.addWidget(chk)
            self.skin_checkboxes.append((sk.key, chk))

        btn_row = QHBoxLayout()
        self.unselect_btn = QPushButton("取消选中该干员")
        self.unselect_btn.clicked.connect(self._on_unselect_all)
        btn_row.addWidget(self.unselect_btn)
        btn_row.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        btn_row.addWidget(buttons)
        layout.addLayout(btn_row)

    def _on_unselect_all(self) -> None:
        self.chk_default.setChecked(False)
        for _, chk in self.skin_checkboxes:
            chk.setChecked(False)
        self.accept()

    def result_selection(self) -> tuple[bool, list[str]]:
        include_default = self.chk_default.isChecked()
        skin_keys = [sk_key for sk_key, chk in self.skin_checkboxes if chk.isChecked()]
        return include_default, skin_keys


class OperatorPoolWidget(QWidget):
    """Multi-dimensional filter (rarity, profession, element) + multi-select operator pool."""

    selection_changed = Signal(list)  # list[SelectionItem]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._operators: list[OperatorInfo] = []
        self._op_by_key: dict[str, OperatorInfo] = {}
        self._duplicate_names: set[str] = set()

        # Active multi-select filters (empty set = all allowed for that dimension)
        self._selected_rarities: set[int] = set()
        self._selected_profs: set[str] = set()
        self._selected_elems: set[str] = set()

        # Selection state: operator.key -> (include_default, list[skin_key])
        self._selections: dict[str, tuple[bool, list[str]]] = {}

        self._rarity_btns: dict[int, QPushButton] = {}
        self._prof_btns: dict[str, QPushButton] = {}
        self._elem_btns: dict[str, QPushButton] = {}
        self._tile_btns: dict[str, QPushButton] = {}

        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # --- Row 1: Rarity ---
        r_row = QHBoxLayout()
        r_row.setSpacing(6)
        r_lbl = QLabel("星级：")
        r_lbl.setFixedWidth(44)
        r_row.addWidget(r_lbl)
        for rarity, text in RARITY_ITEMS:
            btn = self._make_filter_btn(text)
            btn.toggled.connect(lambda checked, r=rarity: self._toggle_rarity(r, checked))
            self._rarity_btns[rarity] = btn
            r_row.addWidget(btn)
        r_row.addStretch(1)
        root.addLayout(r_row)

        # --- Row 2: Profession (with icons) ---
        p_row = QHBoxLayout()
        p_row.setSpacing(6)
        p_lbl = QLabel("职业：")
        p_lbl.setFixedWidth(44)
        p_row.addWidget(p_lbl)
        for key, text, icon_file in PROF_ITEMS:
            btn = self._make_filter_btn(text, icon_file)
            btn.toggled.connect(lambda checked, k=key: self._toggle_prof(k, checked))
            self._prof_btns[key] = btn
            p_row.addWidget(btn)
        p_row.addStretch(1)
        root.addLayout(p_row)

        # --- Row 3: Element (with icons) ---
        e_row = QHBoxLayout()
        e_row.setSpacing(6)
        e_lbl = QLabel("属性：")
        e_lbl.setFixedWidth(44)
        e_row.addWidget(e_lbl)
        for key, text, icon_file in ELEM_ITEMS:
            btn = self._make_filter_btn(text, icon_file)
            btn.toggled.connect(lambda checked, k=key: self._toggle_elem(k, checked))
            self._elem_btns[key] = btn
            e_row.addWidget(btn)
        e_row.addStretch(1)
        root.addLayout(e_row)

        # --- Search & Batch Actions Row ---
        tool_row = QHBoxLayout()
        tool_row.setSpacing(6)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("关键词过滤（中文名 / 英文代号）...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._rebuild_pool_grid)
        tool_row.addWidget(self.search_input, stretch=1)

        self.reset_filter_btn = QPushButton("重置筛选")
        self.reset_filter_btn.setObjectName("SmallBtn")
        self.reset_filter_btn.clicked.connect(self.reset_filters)
        tool_row.addWidget(self.reset_filter_btn)

        self.select_all_btn = QPushButton("全选当前")
        self.select_all_btn.setObjectName("SmallBtn")
        self.select_all_btn.clicked.connect(self.select_all_visible)
        tool_row.addWidget(self.select_all_btn)

        self.clear_sel_btn = QPushButton("清空已选")
        self.clear_sel_btn.setObjectName("SmallBtn")
        self.clear_sel_btn.clicked.connect(self.clear_selections)
        tool_row.addWidget(self.clear_sel_btn)

        root.addLayout(tool_row)

        # --- Pool Scroll Area (3-column multi-select grid) ---
        self.pool_scroll = QScrollArea()
        self.pool_scroll.setObjectName("PoolScroll")
        self.pool_scroll.setWidgetResizable(True)
        self.pool_scroll.setMinimumHeight(230)
        self.pool_scroll.setFrameShape(QFrame.Shape.StyledPanel)

        self.pool_container = QWidget()
        self.pool_grid = QGridLayout(self.pool_container)
        self.pool_grid.setContentsMargins(8, 8, 8, 8)
        self.pool_grid.setSpacing(8)
        self.pool_scroll.setWidget(self.pool_container)
        root.addWidget(self.pool_scroll, stretch=1)

        # --- Summary Label ---
        self.summary_label = QLabel("正在加载干员池...")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet("color: #475569; font-size: 12px;")
        root.addWidget(self.summary_label)

    @staticmethod
    def _make_filter_btn(text: str, icon_file: str | None = None) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("FilterBtn")
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if icon_file:
            icon = _load_icon(icon_file)
            if not icon.isNull():
                btn.setIcon(icon)
                btn.setIconSize(QSize(16, 16))
        return btn

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def set_operators(self, operators: list[OperatorInfo]) -> None:
        self._operators = list(operators)
        self._op_by_key = {op.key: op for op in self._operators}

        name_counts: dict[str, int] = {}
        for op in self._operators:
            name_counts[op.name] = name_counts.get(op.name, 0) + 1
        self._duplicate_names = {name for name, cnt in name_counts.items() if cnt > 1}

        # Prune selections for keys that no longer exist
        self._selections = {
            k: v for k, v in self._selections.items() if k in self._op_by_key
        }
        self._rebuild_pool_grid()
        self._emit_selection_changed()

    def get_selections(self) -> list[SelectionItem]:
        items: list[SelectionItem] = []
        for op in self._operators:
            if op.key in self._selections:
                inc_def, skin_keys = self._selections[op.key]
                sel = SelectionItem(
                    operator=op,
                    include_default=inc_def,
                    skin_keys=list(skin_keys),
                )
                if sel.has_any_appearance:
                    items.append(sel)
        return items

    def visible_operators(self) -> list[OperatorInfo]:
        kw = self.search_input.text().strip().lower()
        result: list[OperatorInfo] = []
        for op in self._operators:
            if self._selected_rarities and op.rarity not in self._selected_rarities:
                continue
            if self._selected_profs and op.prof not in self._selected_profs:
                continue
            if self._selected_elems and op.elem not in self._selected_elems:
                continue
            if kw:
                hay = f"{op.name} {op.codename} {op.key}".lower()
                if kw not in hay:
                    continue
            result.append(op)
        return result

    def reset_filters(self) -> None:
        self._selected_rarities.clear()
        self._selected_profs.clear()
        self._selected_elems.clear()
        for btn in (
            list(self._rarity_btns.values())
            + list(self._prof_btns.values())
            + list(self._elem_btns.values())
        ):
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self._rebuild_pool_grid()

    def select_all_visible(self) -> None:
        for op in self.visible_operators():
            if op.key not in self._selections:
                self._selections[op.key] = (True, [s.key for s in op.skins])
        self._refresh_all_tile_styles()
        self._emit_selection_changed()

    def clear_selections(self) -> None:
        self._selections.clear()
        self._refresh_all_tile_styles()
        self._emit_selection_changed()

    def set_controls_enabled(self, enabled: bool) -> None:
        for btn in (
            list(self._rarity_btns.values())
            + list(self._prof_btns.values())
            + list(self._elem_btns.values())
            + list(self._tile_btns.values())
        ):
            btn.setEnabled(enabled)
        self.search_input.setEnabled(enabled)
        self.reset_filter_btn.setEnabled(enabled)
        self.select_all_btn.setEnabled(enabled)
        self.clear_sel_btn.setEnabled(enabled)

    # ------------------------------------------------------------------
    # Internal filter & tile logic
    # ------------------------------------------------------------------
    def _toggle_rarity(self, rarity: int, checked: bool) -> None:
        if checked:
            self._selected_rarities.add(rarity)
        else:
            self._selected_rarities.discard(rarity)
        self._rebuild_pool_grid()

    def _toggle_prof(self, prof: str, checked: bool) -> None:
        if checked:
            self._selected_profs.add(prof)
        else:
            self._selected_profs.discard(prof)
        self._rebuild_pool_grid()

    def _toggle_elem(self, elem: str, checked: bool) -> None:
        if checked:
            self._selected_elems.add(elem)
        else:
            self._selected_elems.discard(elem)
        self._rebuild_pool_grid()

    def _rebuild_pool_grid(self) -> None:
        while self.pool_grid.count():
            item = self.pool_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._tile_btns.clear()

        visible = self.visible_operators()
        cols = 3
        for idx, op in enumerate(visible):
            btn = QPushButton()
            btn.setObjectName("OperatorTile")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setMinimumHeight(46)

            # Attach profession icon on the tile for instant visual recognition
            icon = _load_icon(f"prof_{op.prof}.jpg")
            if not icon.isNull():
                btn.setIcon(icon)
                btn.setIconSize(QSize(18, 18))

            btn.clicked.connect(lambda _checked=False, k=op.key: self._on_tile_clicked(k))
            self._tile_btns[op.key] = btn
            self._update_tile_visual(op.key)
            self.pool_grid.addWidget(btn, idx // cols, idx % cols)

        # Fill trailing spacer row so tiles stay top-aligned
        self.pool_grid.setRowStretch((len(visible) // cols) + 1, 1)
        for c in range(cols):
            self.pool_grid.setColumnStretch(c, 1)

        self._update_summary_label(len(visible))

    def _on_tile_clicked(self, key: str) -> None:
        op = self._op_by_key.get(key)
        if op is None:
            return

        if op.skins:
            # Operator has skins -> pop up sub-options to select default and/or skins
            cur_def, cur_skins = self._selections.get(key, (True, []))
            dlg = SkinSelectionDialog(
                op,
                current_default=cur_def,
                current_skin_keys=cur_skins,
                parent=self,
            )
            if dlg.exec() == QDialog.DialogCode.Accepted:
                inc_def, skin_keys = dlg.result_selection()
                if inc_def or skin_keys:
                    self._selections[key] = (inc_def, skin_keys)
                else:
                    self._selections.pop(key, None)
            # Re-sync tile visual state regardless of accept/cancel
            self._update_tile_visual(key)
            self._emit_selection_changed()
            return

        # Standard operator without skins -> simple multi-select toggle
        if key in self._selections:
            self._selections.pop(key, None)
        else:
            self._selections[key] = (True, [])
        self._update_tile_visual(key)
        self._emit_selection_changed()

    def _refresh_all_tile_styles(self) -> None:
        for key in self._tile_btns:
            self._update_tile_visual(key)

    def _update_tile_visual(self, key: str) -> None:
        btn = self._tile_btns.get(key)
        op = self._op_by_key.get(key)
        if btn is None or op is None:
            return

        name_str = f"{op.name}({op.key[-1]})" if op.name in self._duplicate_names else op.name
        elem_cn = ELEM_LABEL_MAP.get(op.elem, op.elem)
        sub_parts = [f"⭐{op.rarity}", elem_cn]

        selected = key in self._selections
        if selected:
            inc_def, skin_keys = self._selections[key]
            if op.skins:
                if inc_def and skin_keys:
                    sub_parts.append(f"默认+{len(skin_keys)}时装")
                elif skin_keys:
                    sub_parts.append(f"仅{len(skin_keys)}时装")
                else:
                    sub_parts.append("仅默认")
        elif op.skins:
            sub_parts.append("含时装")

        btn.setText(f"{name_str}\n{' · '.join(sub_parts)}")
        btn.blockSignals(True)
        btn.setChecked(selected)
        btn.blockSignals(False)

        tip_lines = [
            f"{op.name} ({op.codename} / {op.key})",
            f"星级: ⭐{op.rarity} | 职业: {PROF_LABEL_MAP.get(op.prof, op.prof)} | 属性: {elem_cn}",
        ]
        if op.skins:
            tip_lines.append("时装: " + "、".join(s.name for s in op.skins) + "（点击可勾选外观）")
        btn.setToolTip("\n".join(tip_lines))

    def _format_selection_tag(self, sel: SelectionItem) -> str:
        op = sel.operator
        base = f"{op.name}({op.key[-1]})" if op.name in self._duplicate_names else op.name
        if op.skins:
            skins = sel.selected_skins
            if sel.include_default and skins:
                return f"{base}(默认+时装)"
            if skins:
                return f"{base}(时装)"
        return base

    def _update_summary_label(self, visible_count: int | None = None) -> None:
        if visible_count is None:
            visible_count = len(self.visible_operators())
        sels = self.get_selections()
        skin_total = sum(len(s.selected_skins) for s in sels)
        extra = f"（含 {skin_total} 套时装）" if skin_total else ""
        header = f"当前筛选显示 {visible_count} / {len(self._operators)} 名干员  |  已选 {len(sels)} 名{extra}"
        if not sels:
            self.summary_label.setText(header)
            self.summary_label.setToolTip("")
            return

        tags = [self._format_selection_tag(s) for s in sels]
        max_show = 12
        if len(tags) > max_show:
            names_text = "、".join(tags[:max_show]) + f" 等共 {len(tags)} 名"
        else:
            names_text = "、".join(tags)
        self.summary_label.setText(f"{header}：{names_text}")
        self.summary_label.setToolTip("已选干员：" + "、".join(tags))

    def _emit_selection_changed(self) -> None:
        self._update_summary_label()
        self.selection_changed.emit(self.get_selections())
