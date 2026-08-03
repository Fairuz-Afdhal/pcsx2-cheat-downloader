from pathlib import Path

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
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.core.gamehacking_source import (
    GHExport,
    PnachSection,
    build_pnach,
    fetch_export,
    filter_results_by_serial,
    search_games,
)
from app.core.installer import InstallConflict, install_pnach
from app.core.library_scanner import ScannedGame
from app.ui.worker import run_in_background


class CheatPickerDialog(QDialog):
    """Search gamehacking.org for a scanned game, pick which cheats to keep, install as pnach."""

    def __init__(self, game: ScannedGame, cheats_folder: Path, parent=None):
        super().__init__(parent)
        self._game = game
        self._cheats_folder = cheats_folder
        self._current_export: GHExport | None = None
        self._section_checkboxes: list[tuple[PnachSection, QCheckBox]] = []
        self._threads = []  # keep background threads alive until they finish

        self.setWindowTitle(f"Find cheats: {game.guessed_title}")
        self.setMinimumSize(820, 600)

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
        self.sections_scroll = QScrollArea()
        self.sections_scroll.setWidgetResizable(True)
        self.sections_container = QWidget()
        self.sections_container_layout = QVBoxLayout(self.sections_container)
        self.sections_scroll.setWidget(self.sections_container)
        sections_layout.addWidget(self.sections_scroll)
        splitter.addWidget(sections_panel)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Selected cheats will be previewed here as pnach…")
        splitter.addWidget(self.preview)

        splitter.setSizes([260, 300, 340])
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
        for section in export.sections:
            checkbox = QCheckBox(section.header)
            checkbox.setChecked(True)
            checkbox.stateChanged.connect(self._update_preview)
            self.sections_container_layout.addWidget(checkbox)
            self._section_checkboxes.append((section, checkbox))
        self.sections_container_layout.addStretch()
        self._update_preview()
        self.status_label.setText(f"{len(export.sections)} cheat(s) found")

    def _on_export_failed(self, message: str) -> None:
        self._set_busy(False)
        QMessageBox.warning(self, "Fetch failed", message)
        self.status_label.setText("Fetch failed")

    def _clear_sections_panel(self) -> None:
        self._current_export = None
        self._section_checkboxes.clear()
        while self.sections_container_layout.count():
            child = self.sections_container_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self.preview.setPlainText("")
        self.info_label.setText("")

    def _selected_sections(self) -> list[PnachSection]:
        return [section for section, checkbox in self._section_checkboxes if checkbox.isChecked()]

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
