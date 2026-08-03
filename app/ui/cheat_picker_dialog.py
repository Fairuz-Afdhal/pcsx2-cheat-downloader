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

from app.core.gamehacking_source import GHCode, GHGame, build_pnach, fetch_game, search_games
from app.core.installer import InstallConflict, install_pnach
from app.core.library_scanner import ScannedGame


class CheatPickerDialog(QDialog):
    """Search gamehacking.org for a scanned game, pick codes, install as pnach."""

    def __init__(self, game: ScannedGame, cheats_folder: Path, parent=None):
        super().__init__(parent)
        self._game = game
        self._cheats_folder = cheats_folder
        self._current_gh_game: GHGame | None = None
        self._code_checkboxes: list[tuple[GHCode, QCheckBox]] = []

        self.setWindowTitle(f"Find cheats: {game.guessed_title}")
        self.setMinimumSize(760, 560)

        layout = QVBoxLayout(self)

        search_row = QHBoxLayout()
        self.search_edit = QLineEdit(game.guessed_title)
        search_btn = QPushButton("Search gamehacking.org")
        search_btn.clicked.connect(self._run_search)
        search_row.addWidget(self.search_edit)
        search_row.addWidget(search_btn)
        layout.addLayout(search_row)

        splitter = QSplitter()

        self.results_list = QListWidget()
        self.results_list.currentRowChanged.connect(self._on_result_selected)
        splitter.addWidget(self.results_list)

        codes_panel = QWidget()
        codes_layout = QVBoxLayout(codes_panel)
        self.serial_label = QLabel("")
        codes_layout.addWidget(self.serial_label)
        self.codes_scroll = QScrollArea()
        self.codes_scroll.setWidgetResizable(True)
        self.codes_container = QWidget()
        self.codes_container_layout = QVBoxLayout(self.codes_container)
        self.codes_scroll.setWidget(self.codes_container)
        codes_layout.addWidget(self.codes_scroll)
        splitter.addWidget(codes_panel)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("Selected codes will be previewed here as pnach…")
        splitter.addWidget(self.preview)

        splitter.setSizes([220, 320, 320])
        layout.addWidget(splitter, 1)

        self.status_label = QLabel(f"Detected CRC: {game.crc or '(unknown - cannot install without a CRC)'}")
        layout.addWidget(self.status_label)

        button_row = QHBoxLayout()
        self.install_btn = QPushButton("Install Selected Codes")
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
        self.status_label.setText("Searching gamehacking.org…")
        try:
            results = search_games(query)
        except Exception as exc:
            QMessageBox.warning(self, "Search failed", str(exc))
            self.status_label.setText("Search failed")
            return
        for result in results:
            item = QListWidgetItem(result.title)
            item.setData(1000, result.game_id)
            self.results_list.addItem(item)
        self.status_label.setText(f"Found {len(results)} matching game(s)")

    def _on_result_selected(self, row: int) -> None:
        self._clear_codes_panel()
        self.install_btn.setEnabled(False)
        if row < 0:
            return
        game_id = self.results_list.item(row).data(1000)
        self.status_label.setText("Fetching cheat codes… (gamehacking.org rate-limits requests, this may take a moment)")
        try:
            gh_game = fetch_game(game_id)
        except Exception as exc:
            QMessageBox.warning(self, "Fetch failed", str(exc))
            self.status_label.setText("Fetch failed")
            return
        self._current_gh_game = gh_game
        self.serial_label.setText(f"Serial: {gh_game.serial or 'unknown'}")
        for code in gh_game.codes:
            checkbox = QCheckBox(code.name if code.is_supported else f"{code.name}  [unsupported format: {code.format_label}]")
            checkbox.setEnabled(code.is_supported)
            checkbox.stateChanged.connect(self._update_preview)
            self.codes_container_layout.addWidget(checkbox)
            self._code_checkboxes.append((code, checkbox))
        self.codes_container_layout.addStretch()
        self.status_label.setText(f"{len(gh_game.codes)} code(s) found")

    def _clear_codes_panel(self) -> None:
        self._code_checkboxes.clear()
        while self.codes_container_layout.count():
            child = self.codes_container_layout.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
        self.preview.setPlainText("")

    def _selected_supported_codes(self) -> list[GHCode]:
        return [code for code, checkbox in self._code_checkboxes if checkbox.isChecked() and code.is_supported]

    def _update_preview(self) -> None:
        selected = self._selected_supported_codes()
        if not selected or self._current_gh_game is None:
            self.preview.setPlainText("")
            self.install_btn.setEnabled(False)
            return
        self.preview.setPlainText(build_pnach(self._current_gh_game.title, selected))
        self.install_btn.setEnabled(bool(self._game.crc))

    def _install_selected(self) -> None:
        selected = self._selected_supported_codes()
        if not selected or self._current_gh_game is None or not self._game.crc:
            return
        content = build_pnach(self._current_gh_game.title, selected)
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
