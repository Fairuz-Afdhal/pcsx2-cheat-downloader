"""Persisted app settings: PCSX2 cheats folder + game library folders."""
import configparser
import json
import os
from dataclasses import dataclass, field
from pathlib import Path


def default_config_dir() -> Path:
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "PCSX2CheatDownloader"


def _candidate_pcsx2_ini_paths() -> list[Path]:
    paths = [Path.home() / "Documents" / "PCSX2" / "inis" / "PCSX2.ini"]
    documents = os.environ.get("USERPROFILE")
    if documents:
        paths.append(Path(documents) / "Documents" / "PCSX2" / "inis" / "PCSX2.ini")
    return paths


def cheats_folder_from_pcsx2_ini(ini_path: Path | None = None) -> str:
    """Read the [Folders] Cheats entry from PCSX2.ini and resolve it relative to the
    ini's data root (the PCSX2 folder containing 'inis'), as PCSX2 itself does."""
    candidates = [ini_path] if ini_path else _candidate_pcsx2_ini_paths()
    for candidate in candidates:
        if not candidate or not candidate.exists():
            continue
        parser = configparser.ConfigParser()
        try:
            parser.read(candidate, encoding="utf-8")
            cheats_value = parser.get("Folders", "Cheats", fallback="cheats").strip()
        except Exception:
            continue
        cheats_path = Path(cheats_value)
        if cheats_path.is_absolute():
            return str(cheats_path)
        data_root = candidate.parent.parent  # .../PCSX2/inis/PCSX2.ini -> .../PCSX2
        return str(data_root / cheats_path)
    return ""


def library_folders_from_pcsx2_ini(ini_path: Path | None = None) -> list[str]:
    """Read [GameList] Paths/RecursivePaths entries from PCSX2.ini - these are the exact
    folders PCSX2 itself scans for games. PCSX2 serializes repeated keys as multiple lines
    with the same name, which configparser can't represent, so this parses raw lines."""
    candidates = [ini_path] if ini_path else _candidate_pcsx2_ini_paths()
    for candidate in candidates:
        if not candidate or not candidate.exists():
            continue
        try:
            lines = candidate.read_text(encoding="utf-8").splitlines()
        except Exception:
            continue

        folders: list[str] = []
        in_gamelist_section = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                in_gamelist_section = stripped == "[GameList]"
                continue
            if not in_gamelist_section or "=" not in stripped:
                continue
            key, _, value = stripped.partition("=")
            if key.strip() in ("Paths", "RecursivePaths"):
                folder = value.strip()
                if folder:
                    folders.append(folder)
        if folders:
            return folders
    return []


def pcsx2_cheats_enabled(ini_path: Path | None = None) -> bool | None:
    """Read [EmuCore] EnableCheats from PCSX2.ini. Returns None if it can't be determined
    (missing ini, missing key) - callers should treat that as 'unknown', not 'disabled'."""
    candidates = [ini_path] if ini_path else _candidate_pcsx2_ini_paths()
    for candidate in candidates:
        if not candidate or not candidate.exists():
            continue
        parser = configparser.ConfigParser()
        try:
            parser.read(candidate, encoding="utf-8")
            value = parser.get("EmuCore", "EnableCheats", fallback=None)
        except Exception:
            continue
        if value is not None:
            return value.strip().lower() == "true"
    return None


def guess_default_cheats_folder() -> str:
    """Prefer the folder PCSX2.ini actually points at; fall back to common install paths."""
    from_ini = cheats_folder_from_pcsx2_ini()
    if from_ini:
        return from_ini
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "PCSX2" / "cheats",
        Path("C:/Program Files/PCSX2/cheats"),
        Path("C:/Program Files (x86)/PCSX2/cheats"),
    ]
    for candidate in candidates:
        if candidate.parent.exists():
            return str(candidate)
    return ""


@dataclass
class Settings:
    cheats_folder: str = field(default_factory=guess_default_cheats_folder)
    library_folders: list[str] = field(default_factory=list)
    main_window_geometry: str = ""  # base64-encoded QByteArray from QMainWindow.saveGeometry()
    cheat_picker_splitter_sizes: list[int] = field(default_factory=list)
    # Per-game (keyed by CRC) remembered cheat-picker state: search text, which gamehacking.org
    # result was picked, and which cheats the user unchecked from the defaults.
    cheat_picker_state: dict = field(default_factory=dict)
    # Path to chdman.exe, only needed if it isn't already on PATH, for reading .chd images.
    chdman_path: str = ""

    @classmethod
    def load(cls, config_dir: Path | None = None) -> "Settings":
        config_dir = config_dir or default_config_dir()
        path = config_dir / "settings.json"
        if not path.exists():
            return cls(library_folders=library_folders_from_pcsx2_ini())
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        return cls(
            cheats_folder=data.get("cheats_folder", guess_default_cheats_folder()),
            library_folders=data.get("library_folders", []),
            main_window_geometry=data.get("main_window_geometry", ""),
            cheat_picker_splitter_sizes=data.get("cheat_picker_splitter_sizes", []),
            cheat_picker_state=data.get("cheat_picker_state", {}),
            chdman_path=data.get("chdman_path", ""),
        )

    def save(self, config_dir: Path | None = None) -> None:
        config_dir = config_dir or default_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        path = config_dir / "settings.json"
        path.write_text(
            json.dumps(
                {
                    "cheats_folder": self.cheats_folder,
                    "library_folders": self.library_folders,
                    "main_window_geometry": self.main_window_geometry,
                    "cheat_picker_splitter_sizes": self.cheat_picker_splitter_sizes,
                    "chdman_path": self.chdman_path,
                    "cheat_picker_state": self.cheat_picker_state,
                }
            ),
            encoding="utf-8",
        )
