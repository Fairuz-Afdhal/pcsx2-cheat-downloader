import base64
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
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
from app.core.scan_cache import load_scan_cache, save_scan_cache
from app.core.settings import Settings, pcsx2_cheats_enabled
from app.ui.cheat_picker_dialog import CheatPickerDialog
from app.ui.settings_dialog import SettingsDialog

COL_TITLE, COL_SERIAL, COL_CRC, COL_INSTALLED, COL_PATH = range(5)
GAME_DATA_ROLE = Qt.UserRole
INSTALLED_COLOR = QColor(72, 199, 116)
NOT_INSTALLED_COLOR = QColor(140, 140, 140)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PCSX2 Cheat Downloader")
        self.setMinimumSize(900, 560)

        self.settings = Settings.load()
        self._games: list[ScannedGame] = []

        self._build_ui()
        self._restore_geometry()
        self._refresh_cheats_enabled_banner()

    def _build_ui(self) -> None:
        toolbar = QToolBar()
        self.addToolBar(toolbar)
        toolbar.addAction("Settings", self._open_settings)
        toolbar.addAction("Scan Library", self._scan_library)
        toolbar.addAction("Open Cheats Folder", self._open_cheats_folder)

        central = QWidget()
        layout = QVBoxLayout(central)

        self.cheats_disabled_banner = QLabel(
            "⚠ PCSX2 has cheats disabled (EnableCheats=false) - installed cheats won't run "
            "until you enable them in PCSX2: System > Enable Cheats"
        )
        self.cheats_disabled_banner.setStyleSheet(
            "background-color: #7a5b00; color: white; padding: 6px; border-radius: 3px;"
        )
        self.cheats_disabled_banner.setWordWrap(True)
        self.cheats_disabled_banner.setVisible(False)
        layout.addWidget(self.cheats_disabled_banner)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Title", "Serial", "CRC", "Installed", "File"])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(True)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_TITLE, QHeaderView.Interactive)
        header.setSectionResizeMode(COL_SERIAL, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(COL_CRC, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(COL_INSTALLED, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(COL_PATH, QHeaderView.Stretch)
        self.table.setColumnWidth(COL_TITLE, 260)

        self.table.doubleClicked.connect(self._open_picker_for_selected_row)
        layout.addWidget(self.table)

        find_cheats_btn = QPushButton("Find Cheats for Selected Game")
        find_cheats_btn.clicked.connect(self._open_picker_for_selected_row)
        layout.addWidget(find_cheats_btn)

        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        if self.settings.cheats_folder:
            self.statusBar().showMessage(f"Cheats folder: {self.settings.cheats_folder}")

    def _restore_geometry(self) -> None:
        if not self.settings.main_window_geometry:
            return
        try:
            self.restoreGeometry(QByteArray(base64.b64decode(self.settings.main_window_geometry)))
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        self.settings.main_window_geometry = base64.b64encode(bytes(self.saveGeometry())).decode("ascii")
        self.settings.save()
        super().closeEvent(event)

    def _refresh_cheats_enabled_banner(self) -> None:
        self.cheats_disabled_banner.setVisible(pcsx2_cheats_enabled() is False)

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.settings, self)
        if dialog.exec():
            self.settings = dialog.result_settings()
            self.settings.save()
            self.statusBar().showMessage(f"Cheats folder: {self.settings.cheats_folder}")
            self._refresh_installed_column()

    def _open_cheats_folder(self) -> None:
        if not self.settings.cheats_folder:
            QMessageBox.information(self, "No cheats folder set", "Set your PCSX2 cheats folder in Settings first.")
            return
        folder = Path(self.settings.cheats_folder)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _scan_library(self) -> None:
        folders = [Path(f) for f in self.settings.library_folders]
        if not folders:
            QMessageBox.information(self, "No library folders", "Add a library folder in Settings first.")
            return
        self.statusBar().showMessage("Scanning library…")
        cache = load_scan_cache()
        self._games = scan_library_folders(folders, cache)
        save_scan_cache(cache)
        self._populate_table()
        self._refresh_cheats_enabled_banner()
        self.statusBar().showMessage(f"Found {len(self._games)} game(s)")

    def _populate_table(self) -> None:
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._games))
        for row, game in enumerate(self._games):
            title_item = QTableWidgetItem(game.guessed_title)
            title_item.setData(GAME_DATA_ROLE, game)
            self.table.setItem(row, COL_TITLE, title_item)

            self.table.setItem(row, COL_SERIAL, self._centered_item(game.serial or "(unknown)"))
            self.table.setItem(row, COL_CRC, self._centered_item(game.crc or "(unknown)"))
            self.table.setItem(row, COL_INSTALLED, self._installed_item(game))

            path_item = QTableWidgetItem(game.path.name)
            path_item.setToolTip(str(game.path))
            self.table.setItem(row, COL_PATH, path_item)
        self.table.setSortingEnabled(True)

    def _centered_item(self, text: str) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignCenter)
        return item

    def _installed_item(self, game: ScannedGame) -> QTableWidgetItem:
        installed = bool(game.crc and self.settings.cheats_folder and self._pnach_path(game).exists())
        item = QTableWidgetItem("✓ Yes" if installed else "– No")
        item.setTextAlignment(Qt.AlignCenter)
        item.setForeground(INSTALLED_COLOR if installed else NOT_INSTALLED_COLOR)
        return item

    def _pnach_path(self, game: ScannedGame) -> Path:
        return Path(self.settings.cheats_folder) / f"{game.crc}.pnach"

    def _refresh_installed_column(self) -> None:
        for row in range(self.table.rowCount()):
            game = self.table.item(row, COL_TITLE).data(GAME_DATA_ROLE)
            self.table.setItem(row, COL_INSTALLED, self._installed_item(game))

    def _selected_game(self) -> ScannedGame | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        return self.table.item(row, COL_TITLE).data(GAME_DATA_ROLE)

    def _open_picker_for_selected_row(self) -> None:
        game = self._selected_game()
        if game is None:
            return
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
        dialog = CheatPickerDialog(game, self.settings, self)
        dialog.exec()
        self.settings.save()
        self._refresh_installed_column()
