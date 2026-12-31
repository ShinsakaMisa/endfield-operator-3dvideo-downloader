"""Reusable custom PySide6 widgets."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QCompleter

from core.models import OperatorInfo


class SearchableOperatorComboBox(QComboBox):
    """Editable QComboBox with substring search across Chinese name, codename, and key."""

    operator_selected = Signal(object)  # OperatorInfo | None

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._operators: list[OperatorInfo] = []
        self._last_valid_index: int = -1

        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(22)
        self.setMinimumWidth(260)

        line_edit = self.lineEdit()
        if line_edit is not None:
            line_edit.setPlaceholderText("输入干员中文名或英文代号搜索...")
            line_edit.setClearButtonEnabled(True)

        completer = QCompleter(self.model(), self)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setCompleter(completer)

        self.currentIndexChanged.connect(self._on_index_changed)
        completer.activated[str].connect(self._on_completer_activated)

    def set_operators(self, operators: list[OperatorInfo], keep_key: str | None = None) -> None:
        self.blockSignals(True)
        self.clear()
        self._operators = list(operators)

        target_idx = 0 if self._operators else -1
        for i, op in enumerate(self._operators):
            skin_badge = f" [含{len(op.skins)}套时装]" if op.skins else ""
            label = f"{op.display_label}{skin_badge}"
            self.addItem(label, userData=op.key)
            if keep_key and op.key == keep_key:
                target_idx = i

        self._last_valid_index = target_idx
        self.setCurrentIndex(target_idx)
        self.blockSignals(False)

        self.operator_selected.emit(self.current_operator())

    def current_operator(self) -> OperatorInfo | None:
        idx = self.currentIndex()
        if 0 <= idx < len(self._operators):
            return self._operators[idx]
        return None

    def _on_index_changed(self, idx: int) -> None:
        if 0 <= idx < len(self._operators):
            self._last_valid_index = idx
            self.operator_selected.emit(self._operators[idx])
        else:
            self.operator_selected.emit(None)

    def _on_completer_activated(self, text: str) -> None:
        idx = self.findText(text, Qt.MatchFlag.MatchExactly)
        if idx >= 0:
            self.setCurrentIndex(idx)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        # Restore last valid selection if user typed partial text without picking an item
        text = self.currentText().strip()
        if self.findText(text, Qt.MatchFlag.MatchExactly) < 0 and 0 <= self._last_valid_index < self.count():
            self.setCurrentIndex(self._last_valid_index)
