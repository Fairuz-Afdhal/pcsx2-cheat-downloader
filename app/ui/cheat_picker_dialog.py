from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.gamehacking_source import (
    GHExport,
    PnachSection,
    build_pnach,
    fetch_export,
    filter_results_by_serial,
    group_sections,
    search_games,
)
from app.core.installer import InstallConflict, install_pnach, pnach_filename
from app.core.library_scanner import ScannedGame
from app.core.settings import Settings
from app.ui.worker import run_in_background

SECTION_DATA_ROLE = Qt.UserRole
DEFAULT_SPLITTER_SIZES = [260, 320, 340]


class CheatPickerDialog(QDialog):
    """Search gamehacking.org for a scanned game, pick which cheats to keep, install as pnach."""

    def __init__(self, game: ScannedGame, settings: Settings, gh_cache: dict | None = None, parent=None):
        super().__init__(parent)
        self._game = game
        self._settings = settings
        self._cheats_folder = Path(settings.cheats_folder)
        self._current_export: GHExport | None = None
        self._threads = []  # keep background threads alive until they finish
        self._saved_state = settings.cheat_picker_state.get(game.crc, {}) if game.crc else {}
        self._gh_cache = gh_cache if gh_cache is not None else {"searches": {}, "exports": {}}

        self.setWindowTitle(f"Find cheats: {game.guessed_title}")
        self.setMinimumSize(860, 620)

        layout = QVBoxLayout(self)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit(self._saved_state.get("search_text") or game.guessed_title)
        self.search_edit.returnPressed.connect(self._run_search)
        self.search_btn = QPushButton("Search gamehacking.org")
        self.search_btn.clicked.connect(self._run_search)
        search_row.addWidget(self.search_edit)
        search_row.addWidget(self.search_btn)
        layout.addLayout(search_row)

        self.show_all_regions_check = QCheckBox(
            f"Show all regions (detected: {game.serial or 'unknown'} - filtering to matching region by default)"
        )
        self.show_all_regions_check.stateChanged.connect(self._run_search)
        layout.addWidget(self.show_all_regions_check)

        self.splitter = QSplitter()

        self.results_list = QListWidget()
        self.results_list.currentRowChanged.connect(self._on_result_selected)
        self.splitter.addWidget(self.results_list)

        sections_panel = QWidget()
        sections_layout = QVBoxLayout(sections_panel)
        self.info_label = QLabel("")
        sections_layout.addWidget(self.info_label)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter cheats by name…")
        self.filter_edit.textChanged.connect(self._apply_filter)
        sections_layout.addWidget(self.filter_edit)

        tree_btn_row = QHBoxLayout()
        select_all_btn = QPushButton("All")
        select_all_btn.clicked.connect(lambda: self._set_all_checked(Qt.Checked))
        select_none_btn = QPushButton("None")
        select_none_btn.clicked.connect(lambda: self._set_all_checked(Qt.Unchecked))
        expand_btn = QPushButton("Expand All")
        expand_btn.clicked.connect(lambda: self.sections_tree.expandAll())
        collapse_btn = QPushButton("Collapse All")
        collapse_btn.clicked.connect(lambda: self.sections_tree.collapseAll())
        tree_btn_row.addWidget(select_all_btn)
        tree_btn_row.addWidget(select_none_btn)
        tree_btn_row.addWidget(expand_btn)
        tree_btn_row.addWidget(collapse_btn)
        sections_layout.addLayout(tree_btn_row)

        self.sections_tree = QTreeWidget()
        self.sections_tree.setHeaderHidden(True)
        self.sections_tree.itemChanged.connect(self._on_tree_item_changed)
        self.sections_tree.currentItemChanged.connect(self._on_current_item_changed)
        sections_layout.addWidget(self.sections_tree, 1)

        sections_layout.addWidget(QLabel("Selected cheat's raw patch:"))
        self.detail_view = QPlainTextEdit()
        self.detail_view.setReadOnly(True)
        self.detail_view.setMaximumHeight(120)
        self.detail_view.setPlaceholderText("Click a cheat to preview just that one here…")
        sections_layout.addWidget(self.detail_view)

        self.splitter.addWidget(sections_panel)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Selected cheats will be previewed here as pnach…")
        self.splitter.addWidget(self.preview)

        self.splitter.setSizes(settings.cheat_picker_splitter_sizes or DEFAULT_SPLITTER_SIZES)
        layout.addWidget(self.splitter, 1)

        self.status_label = QLabel(f"Detected CRC: {game.crc or '(unknown - cannot install without a CRC)'}")
        layout.addWidget(self.status_label)

        button_row = QHBoxLayout()
        self.install_btn = QPushButton("Install Selected Cheats")
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self._install_selected)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        button_row.addStretch()
        button_row.addWidget(self.install_btn)
        button_row.addWidget(close_btn)
        layout.addLayout(button_row)

        self._run_search()

    def _persist_state(self) -> None:
        self._settings.cheat_picker_splitter_sizes = self.splitter.sizes()
        if self._game.crc:
            self._settings.cheat_picker_state[self._game.crc] = {
                "search_text": self.search_edit.text().strip(),
                "selected_game_id": self._current_export.game_id if self._current_export else None,
                "unchecked_paths": self._collect_unchecked_paths(),
            }

    def closeEvent(self, event) -> None:
        # Covers the window's X button / Alt+F4. accept()/reject() (Close button, Escape)
        # go through QDialog.done() and do NOT trigger closeEvent, so they're handled below.
        self._persist_state()
        super().closeEvent(event)

    def accept(self) -> None:
        self._persist_state()
        super().accept()

    def reject(self) -> None:
        self._persist_state()
        super().reject()

    def _run_search(self) -> None:
        query = self.search_edit.text().strip()
        if not query:
            return
        self.results_list.clear()
        self._set_busy(True, "Searching gamehacking.org…")

        show_all = self.show_all_regions_check.isChecked()
        serial = self._game.serial

        def work():
            results = search_games(query, cache=self._gh_cache)
            return results if show_all else filter_results_by_serial(results, serial)

        self._threads.append(run_in_background(self, work, self._on_search_done, self._on_search_failed))

    def _on_search_done(self, results) -> None:
        self._set_busy(False)
        wanted_game_id = self._saved_state.get("selected_game_id")
        select_row = -1
        for row, result in enumerate(results):
            item = QListWidgetItem(result.title)
            item.setData(1000, result.game_id)
            self.results_list.addItem(item)
            if wanted_game_id and result.game_id == wanted_game_id:
                select_row = row
        self.status_label.setText(f"Found {len(results)} matching game(s)")
        if select_row >= 0:
            self.results_list.setCurrentRow(select_row)

    def _on_search_failed(self, message: str) -> None:
        self._set_busy(False)
        QMessageBox.warning(self, "Search failed", message)
        self.status_label.setText("Search failed")

    def _on_result_selected(self, row: int) -> None:
        self._clear_sections_panel()
        self.install_btn.setEnabled(False)
        if row < 0:
            return
        game_id = self.results_list.item(row).data(1000)
        self._set_busy(True, "Fetching cheats…")

        self._threads.append(
            run_in_background(
                self, lambda: fetch_export(game_id, cache=self._gh_cache), self._on_export_done, self._on_export_failed
            )
        )

    def _on_export_done(self, export: GHExport) -> None:
        self._set_busy(False)
        self._current_export = export
        self.info_label.setText(f"Serial: {export.serial or 'unknown'}  |  {len(export.sections)} cheat(s) found")

        self.sections_tree.blockSignals(True)
        for group_name, leaves in group_sections(export.sections).items():
            count = sum(len(variants) for variants in leaves.values())
            group_item = QTreeWidgetItem(self.sections_tree, [f"{group_name}  ({count})"])
            group_item.setFlags(group_item.flags() | Qt.ItemIsUserCheckable)
            group_item.setCheckState(0, Qt.Checked)
            for leaf_name, variants in leaves.items():
                if len(variants) == 1:
                    leaf_item = QTreeWidgetItem(group_item, [leaf_name])
                    leaf_item.setFlags(leaf_item.flags() | Qt.ItemIsUserCheckable)
                    leaf_item.setCheckState(0, Qt.Checked)
                    leaf_item.setData(0, SECTION_DATA_ROLE, variants[0])
                else:
                    # Only the first variant is enabled by default - the others are kept
                    # visible (not hidden) in case that one doesn't work for this game copy.
                    leaf_item = QTreeWidgetItem(group_item, [f"{leaf_name}  ({len(variants)} variants)"])
                    leaf_item.setFlags(leaf_item.flags() | Qt.ItemIsUserCheckable)
                    for index, variant in enumerate(variants, start=1):
                        variant_item = QTreeWidgetItem(leaf_item, [f"Variant {index}"])
                        variant_item.setFlags(variant_item.flags() | Qt.ItemIsUserCheckable)
                        variant_item.setCheckState(0, Qt.Checked if index == 1 else Qt.Unchecked)
                        variant_item.setData(0, SECTION_DATA_ROLE, variant)
                    self._propagate_to_ancestors(leaf_item)
            self._propagate_to_ancestors(group_item)

        if self._saved_state.get("selected_game_id") == export.game_id:
            self._apply_unchecked_paths(self._saved_state.get("unchecked_paths", []))

        self.sections_tree.collapseAll()
        self.sections_tree.blockSignals(False)

        self._update_preview()
        self.status_label.setText(f"{len(export.sections)} cheat(s) found")

    def _on_export_failed(self, message: str) -> None:
        self._set_busy(False)
        QMessageBox.warning(self, "Fetch failed", message)
        self.status_label.setText("Fetch failed")

    def _clear_sections_panel(self) -> None:
        self._current_export = None
        self.filter_edit.clear()
        self.sections_tree.blockSignals(True)
        self.sections_tree.clear()
        self.sections_tree.blockSignals(False)
        self.preview.setPlainText("")
        self.detail_view.setPlainText("")
        self.info_label.setText("")

    def _apply_filter(self, text: str) -> None:
        text = text.strip().lower()
        for i in range(self.sections_tree.topLevelItemCount()):
            group_item = self.sections_tree.topLevelItem(i)
            if not text:
                group_item.setHidden(False)
                group_item.setExpanded(False)
                for j in range(group_item.childCount()):
                    group_item.child(j).setHidden(False)
                continue
            group_matches = text in group_item.text(0).lower()
            any_visible = False
            for j in range(group_item.childCount()):
                leaf_item = group_item.child(j)
                visible = group_matches or text in leaf_item.text(0).lower()
                leaf_item.setHidden(not visible)
                any_visible = any_visible or visible
            group_item.setHidden(not any_visible)
            group_item.setExpanded(any_visible)

    def _on_current_item_changed(self, current: QTreeWidgetItem | None, previous) -> None:
        if current is None:
            self.detail_view.setPlainText("")
            return
        section = current.data(0, SECTION_DATA_ROLE)
        if section is None:
            self.detail_view.setPlainText("(this entry has multiple cheats - expand it and select one)")
        else:
            self.detail_view.setPlainText(section.body)

    def _on_tree_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        self.sections_tree.blockSignals(True)
        state = item.checkState(0)
        if state != Qt.PartiallyChecked:
            self._propagate_to_children(item, state)
        self._propagate_to_ancestors(item.parent())
        self.sections_tree.blockSignals(False)
        self._update_preview()

    def _propagate_to_children(self, item: QTreeWidgetItem, state: Qt.CheckState) -> None:
        for i in range(item.childCount()):
            child = item.child(i)
            child.setCheckState(0, state)
            self._propagate_to_children(child, state)

    def _propagate_to_ancestors(self, item: QTreeWidgetItem | None) -> None:
        while item is not None:
            states = {item.child(i).checkState(0) for i in range(item.childCount())}
            if states == {Qt.Checked}:
                item.setCheckState(0, Qt.Checked)
            elif states == {Qt.Unchecked}:
                item.setCheckState(0, Qt.Unchecked)
            else:
                item.setCheckState(0, Qt.PartiallyChecked)
            item = item.parent()

    def _set_all_checked(self, state: Qt.CheckState) -> None:
        self.sections_tree.blockSignals(True)
        for i in range(self.sections_tree.topLevelItemCount()):
            top_item = self.sections_tree.topLevelItem(i)
            top_item.setCheckState(0, state)
            self._propagate_to_children(top_item, state)
        self.sections_tree.blockSignals(False)
        self._update_preview()

    def _iter_leaf_items(self, item: QTreeWidgetItem | None = None):
        if item is None:
            for i in range(self.sections_tree.topLevelItemCount()):
                yield from self._iter_leaf_items(self.sections_tree.topLevelItem(i))
            return
        if item.childCount() == 0:
            yield item
        else:
            for i in range(item.childCount()):
                yield from self._iter_leaf_items(item.child(i))

    def _item_path_key(self, item: QTreeWidgetItem) -> list[str]:
        """Stable-ish identity for a leaf item across re-fetches of the same game: its
        display text at every level, root to leaf (group name, cheat name, variant)."""
        parts = []
        while item is not None:
            parts.append(item.text(0))
            item = item.parent()
        return list(reversed(parts))

    def _collect_unchecked_paths(self) -> list[list[str]]:
        return [self._item_path_key(item) for item in self._iter_leaf_items() if item.checkState(0) != Qt.Checked]

    def _apply_unchecked_paths(self, paths: list[list[str]]) -> None:
        path_set = {tuple(p) for p in paths}
        for item in list(self._iter_leaf_items()):
            if tuple(self._item_path_key(item)) in path_set:
                item.setCheckState(0, Qt.Unchecked)
                self._propagate_to_ancestors(item.parent())

    def _selected_sections(self) -> list[PnachSection]:
        return [
            item.data(0, SECTION_DATA_ROLE)
            for item in self._iter_leaf_items()
            if item.checkState(0) == Qt.Checked
        ]

    def _update_preview(self) -> None:
        selected = self._selected_sections()
        if not selected or self._current_export is None:
            self.preview.setPlainText("")
            self.install_btn.setEnabled(False)
            return
        self.preview.setPlainText(build_pnach(self._current_export.title, selected))
        self.install_btn.setEnabled(bool(self._game.crc))

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self.search_btn.setEnabled(not busy)
        self.results_list.setEnabled(not busy)
        if message:
            self.status_label.setText(message)

    def _install_selected(self) -> None:
        selected = self._selected_sections()
        if not selected or self._current_export is None or not self._game.crc:
            return
        content = build_pnach(self._current_export.title, selected)
        overwrite = False
        while True:
            try:
                target, backup = install_pnach(
                    self._cheats_folder, self._game.serial, self._game.crc, content, overwrite=overwrite
                )
                if backup:
                    self.status_label.setText(f"Installed to {target} (previous version backed up to {backup.name})")
                else:
                    self.status_label.setText(f"Installed to {target}")
                return
            except InstallConflict:
                reply = QMessageBox.question(
                    self,
                    "File exists",
                    f"{pnach_filename(self._game.serial, self._game.crc)} already exists in the cheats folder. "
                    "Overwrite it?",
                )
                if reply != QMessageBox.Yes:
                    self.status_label.setText("Install cancelled")
                    return
                overwrite = True
            except Exception as exc:
                QMessageBox.critical(self, "Install failed", str(exc))
                return
