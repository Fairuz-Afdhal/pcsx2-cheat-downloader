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
from app.core.installer import InstallConflict, install_pnach
from app.core.library_scanner import ScannedGame
from app.ui.worker import run_in_background

SECTION_DATA_ROLE = Qt.UserRole


class CheatPickerDialog(QDialog):
    """Search gamehacking.org for a scanned game, pick which cheats to keep, install as pnach."""

    def __init__(self, game: ScannedGame, cheats_folder: Path, parent=None):
        super().__init__(parent)
        self._game = game
        self._cheats_folder = cheats_folder
        self._current_export: GHExport | None = None
        self._threads = []  # keep background threads alive until they finish

        self.setWindowTitle(f"Find cheats: {game.guessed_title}")
        self.setMinimumSize(860, 620)

        layout = QVBoxLayout(self)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit(game.guessed_title)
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

        splitter = QSplitter()

        self.results_list = QListWidget()
        self.results_list.currentRowChanged.connect(self._on_result_selected)
        splitter.addWidget(self.results_list)

        sections_panel = QWidget()
        sections_layout = QVBoxLayout(sections_panel)
        self.info_label = QLabel("")
        sections_layout.addWidget(self.info_label)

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
        sections_layout.addWidget(self.sections_tree)
        splitter.addWidget(sections_panel)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Selected cheats will be previewed here as pnach…")
        splitter.addWidget(self.preview)

        splitter.setSizes([260, 320, 340])
        layout.addWidget(splitter, 1)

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

    def _run_search(self) -> None:
        query = self.search_edit.text().strip()
        if not query:
            return
        self.results_list.clear()
        self._set_busy(True, "Searching gamehacking.org…")

        show_all = self.show_all_regions_check.isChecked()
        serial = self._game.serial

        def work():
            results = search_games(query)
            return results if show_all else filter_results_by_serial(results, serial)

        self._threads.append(run_in_background(self, work, self._on_search_done, self._on_search_failed))

    def _on_search_done(self, results) -> None:
        self._set_busy(False)
        for result in results:
            item = QListWidgetItem(result.title)
            item.setData(1000, result.game_id)
            self.results_list.addItem(item)
        self.status_label.setText(f"Found {len(results)} matching game(s)")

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
            run_in_background(self, lambda: fetch_export(game_id), self._on_export_done, self._on_export_failed)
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
        self.sections_tree.blockSignals(True)
        self.sections_tree.clear()
        self.sections_tree.blockSignals(False)
        self.preview.setPlainText("")
        self.info_label.setText("")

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
                target = install_pnach(self._cheats_folder, self._game.crc, content, overwrite=overwrite)
                self.status_label.setText(f"Installed to {target}")
                return
            except InstallConflict:
                reply = QMessageBox.question(
                    self,
                    "File exists",
                    f"{self._game.crc}.pnach already exists in the cheats folder. Overwrite it?",
                )
                if reply != QMessageBox.Yes:
                    self.status_label.setText("Install cancelled")
                    return
                overwrite = True
            except Exception as exc:
                QMessageBox.critical(self, "Install failed", str(exc))
                return
