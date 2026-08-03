from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QVBoxLayout,
)

from app.core.settings import Settings


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(480)
        self._settings = settings

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("PCSX2 cheats folder:"))
        cheats_row = QHBoxLayout()
        self.cheats_folder_edit = QLineEdit(settings.cheats_folder)
        browse_cheats_btn = QPushButton("Browse…")
        browse_cheats_btn.clicked.connect(self._browse_cheats_folder)
        cheats_row.addWidget(self.cheats_folder_edit)
        cheats_row.addWidget(browse_cheats_btn)
        layout.addLayout(cheats_row)

        layout.addWidget(QLabel("Game library folders:"))
        self.library_list = QListWidget()
        self.library_list.addItems(settings.library_folders)
        layout.addWidget(self.library_list)

        library_btn_row = QHBoxLayout()
        add_folder_btn = QPushButton("Add folder…")
        add_folder_btn.clicked.connect(self._add_library_folder)
        remove_folder_btn = QPushButton("Remove selected")
        remove_folder_btn.clicked.connect(self._remove_selected_library_folder)
        library_btn_row.addWidget(add_folder_btn)
        library_btn_row.addWidget(remove_folder_btn)
        layout.addLayout(library_btn_row)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse_cheats_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select PCSX2 cheats folder", self.cheats_folder_edit.text())
        if folder:
            self.cheats_folder_edit.setText(folder)

    def _add_library_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select game library folder")
        if folder:
            self.library_list.addItem(folder)

    def _remove_selected_library_folder(self) -> None:
        for item in self.library_list.selectedItems():
            self.library_list.takeItem(self.library_list.row(item))

    def result_settings(self) -> Settings:
        return Settings(
            cheats_folder=self.cheats_folder_edit.text().strip(),
            library_folders=[self.library_list.item(i).text() for i in range(self.library_list.count())],
        )
