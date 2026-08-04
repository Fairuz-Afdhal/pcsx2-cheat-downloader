import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.core.gamehacking_source import (
    GHExport,
    PnachSection,
    build_pnach,
    default_selected_sections,
    fetch_export,
    filter_results_by_serial,
    search_games,
)
from app.core.installer import InstallConflict, install_pnach
from app.core.library_scanner import ScannedGame
from app.core.settings import Settings
from app.ui.worker import run_in_background

COL_INCLUDE, COL_GAME, COL_MATCHED, COL_CHEATS, COL_STATUS = range(5)


class BatchInstallDialog(QDialog):
    """Sequentially searches gamehacking.org for each selected game, auto-picking the
    top region-matched result and its default cheat selection, then lets the user review
    and install matches in one batch. Not a substitute for the single-game picker's manual
    review - this is a best-effort convenience for going through many games at once.

    Non-modal by design (the caller uses .show(), not .exec()) so a long batch doesn't
    block using the rest of the app while it runs."""

    installed_changed = Signal()

    def __init__(self, games: list[ScannedGame], settings: Settings, gh_cache: dict | None = None, parent=None):
        super().__init__(parent)
        self._games = games
        self._settings = settings
        self._cheats_folder = Path(settings.cheats_folder)
        self._gh_cache = gh_cache if gh_cache is not None else {"searches": {}, "exports": {}}
        self._threads = []
        self._results: dict[int, tuple[GHExport, list[PnachSection]]] = {}
        self._process_index = 0
        self._start_time = time.monotonic()

        self.setWindowTitle(f"Batch install cheats for {len(games)} game(s)")
        self.setMinimumSize(820, 520)

        layout = QVBoxLayout(self)

        self.overwrite_check = QCheckBox("Overwrite existing pnach files (previous version backed up to .bak)")
        layout.addWidget(self.overwrite_check)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, len(games))
        layout.addWidget(self.progress_bar)

        self.table = QTableWidget(len(games), 5)
        self.table.setHorizontalHeaderLabels(["Install", "Game", "Matched on gamehacking.org", "Cheats", "Status"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_GAME, QHeaderView.Stretch)
        header.setSectionResizeMode(COL_MATCHED, QHeaderView.Stretch)
        for row, game in enumerate(games):
            include_item = QTableWidgetItem()
            include_item.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            include_item.setCheckState(Qt.Unchecked)
            self.table.setItem(row, COL_INCLUDE, include_item)
            self.table.setItem(row, COL_GAME, QTableWidgetItem(game.guessed_title))
            self.table.setItem(row, COL_MATCHED, QTableWidgetItem(""))
            self.table.setItem(row, COL_CHEATS, QTableWidgetItem(""))
            self.table.setItem(row, COL_STATUS, QTableWidgetItem("Pending…"))
        layout.addWidget(self.table)

        self.status_label = QLabel("Searching gamehacking.org for each game (one at a time)…")
        layout.addWidget(self.status_label)

        button_row = QHBoxLayout()
        self.install_btn = QPushButton("Install Checked")
        self.install_btn.setEnabled(False)
        self.install_btn.clicked.connect(self._install_checked)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        button_row.addStretch()
        button_row.addWidget(self.install_btn)
        button_row.addWidget(close_btn)
        layout.addLayout(button_row)

        self._process_next()

    def _process_next(self) -> None:
        if self._process_index >= len(self._games):
            self.progress_bar.setValue(len(self._games))
            self.status_label.setText("Done searching - review matches below, then Install Checked.")
            self.install_btn.setEnabled(True)
            return

        row = self._process_index
        game = self._games[row]
        self.table.setItem(row, COL_STATUS, QTableWidgetItem("Searching…"))
        self.status_label.setText(f"Processing {row + 1}/{len(self._games)}: {game.guessed_title}{self._eta_suffix()}")

        def work():
            results = filter_results_by_serial(search_games(game.guessed_title, cache=self._gh_cache), game.serial)
            if not results:
                return None
            export = fetch_export(results[0].game_id, cache=self._gh_cache)
            selected = default_selected_sections(export.sections)
            return export, selected

        on_success = lambda result, r=row: self._handle_row_result(r, result)
        on_error = lambda message, r=row: self._handle_row_error(r, message)
        self._threads.append(run_in_background(self, work, on_success, on_error))

    def _eta_suffix(self) -> str:
        completed = self._process_index
        if completed == 0:
            return ""
        elapsed = time.monotonic() - self._start_time
        remaining = len(self._games) - completed
        eta_seconds = (elapsed / completed) * remaining
        return f"  (~{eta_seconds:.0f}s remaining)"

    def _handle_row_result(self, row: int, result) -> None:
        if result is None:
            self.table.setItem(row, COL_STATUS, QTableWidgetItem("No match found"))
        else:
            export, selected = result
            self._results[row] = (export, selected)
            self.table.setItem(row, COL_MATCHED, QTableWidgetItem(export.title))
            self.table.setItem(row, COL_CHEATS, QTableWidgetItem(str(len(selected))))
            self.table.setItem(row, COL_STATUS, QTableWidgetItem("Matched"))
            self.table.item(row, COL_INCLUDE).setCheckState(Qt.Checked)
        self._process_index += 1
        self.progress_bar.setValue(self._process_index)
        self._process_next()

    def _handle_row_error(self, row: int, message: str) -> None:
        self.table.setItem(row, COL_STATUS, QTableWidgetItem(f"Error: {message}"))
        self._process_index += 1
        self.progress_bar.setValue(self._process_index)
        self._process_next()

    def _install_checked(self) -> None:
        overwrite = self.overwrite_check.isChecked()
        installed = skipped = failed = 0
        for row, game in enumerate(self._games):
            if self.table.item(row, COL_INCLUDE).checkState() != Qt.Checked:
                continue
            data = self._results.get(row)
            if not data or not game.crc:
                failed += 1
                self.table.setItem(row, COL_STATUS, QTableWidgetItem("Failed: no CRC or match"))
                continue
            export, selected = data
            content = build_pnach(export.title, selected)
            try:
                install_pnach(self._cheats_folder, game.serial, game.crc, content, overwrite=overwrite)
                installed += 1
                self.table.setItem(row, COL_STATUS, QTableWidgetItem("Installed"))
            except InstallConflict:
                skipped += 1
                self.table.setItem(row, COL_STATUS, QTableWidgetItem("Skipped (already exists)"))
            except Exception as exc:
                failed += 1
                self.table.setItem(row, COL_STATUS, QTableWidgetItem(f"Failed: {exc}"))

        self.installed_changed.emit()
        QMessageBox.information(
            self,
            "Batch install complete",
            f"Installed: {installed}\nSkipped (already exists): {skipped}\nFailed: {failed}",
        )
