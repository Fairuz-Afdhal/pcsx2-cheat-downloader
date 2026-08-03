from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from app.core.library_scanner import ScannedGame, scan_library_folders
from app.core.settings import Settings
from app.ui.cheat_picker_dialog import CheatPickerDialog
from app.ui.settings_dialog import SettingsDialog

COL_TITLE, COL_SERIAL, COL_CRC, COL_PATH = range(4)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PCSX2 Cheat Downloader")
        self.setMinimumSize(900, 560)

        self.settings = Settings.load()
        self._games: list[ScannedGame] = []

        self._build_ui()

    def _build_ui(self) -> None:
        toolbar = QToolBar()
        self.addToolBar(toolbar)
        toolbar.addAction("Settings", self._open_settings)
        toolbar.addAction("Scan Library", self._scan_library)

        central = QWidget()
        layout = QVBoxLayout(central)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Title", "Serial", "CRC", "Path"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(COL_TITLE, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(COL_PATH, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._open_picker_for_selected_row)
        layout.addWidget(self.table)

        find_cheats_btn = QPushButton("Find Cheats for Selected Game")
        find_cheats_btn.clicked.connect(self._open_picker_for_selected_row)
        layout.addWidget(find_cheats_btn)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        if self.settings.cheats_folder:
            self.statusBar().showMessage(f"Cheats folder: {self.settings.cheats_folder}")

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            self.settings = dialog.result_settings()
            self.settings.save()
            self.statusBar().showMessage(f"Cheats folder: {self.settings.cheats_folder}")

    def _scan_library(self) -> None:
        folders = [Path(f) for f in self.settings.library_folders]
        if not folders:
            QMessageBox.information(self, "No library folders", "Add a library folder in Settings first.")
            return
        self.statusBar().showMessage("Scanning library…")
        self._games = scan_library_folders(folders)
        self._populate_table()
        self.statusBar().showMessage(f"Found {len(self._games)} game(s)")

    def _populate_table(self) -> None:
        self.table.setRowCount(len(self._games))
        for row, game in enumerate(self._games):
            self.table.setItem(row, COL_TITLE, QTableWidgetItem(game.guessed_title))
            self.table.setItem(row, COL_SERIAL, QTableWidgetItem(game.serial or "(unknown)"))
            self.table.setItem(row, COL_CRC, QTableWidgetItem(game.crc or "(unknown)"))
            self.table.setItem(row, COL_PATH, QTableWidgetItem(str(game.path)))

    def _open_picker_for_selected_row(self) -> None:
        row = self.table.currentRow()
        if row < 0 or row >= len(self._games):
            return
        game = self._games[row]
        if not self.settings.cheats_folder:
            QMessageBox.warning(self, "No cheats folder set", "Set your PCSX2 cheats folder in Settings first.")
            return
        if not game.crc:
            QMessageBox.warning(
                self,
                "CRC not detected",
                f"Couldn't determine the CRC for {game.guessed_title} from its ISO, so a "
                "cheat file can't be installed for it (PCSX2 needs the CRC to name the file).",
            )
            return
        dialog = CheatPickerDialog(game, Path(self.settings.cheats_folder), self)
        dialog.exec()
