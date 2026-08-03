"""Scans folders for PS2 .iso files and extracts a serial + CRC + guessed title for each."""
import re
from dataclasses import dataclass
from pathlib import Path

from .iso_reader import read_game_info

_TITLE_CLEANUP_RE = re.compile(r"[\[\(][^\]\)]*[\]\)]")  # strip "(USA)", "[SLUS-20404]" tags


@dataclass(frozen=True)
class ScannedGame:
    path: Path
    guessed_title: str
    serial: str | None  # None if SYSTEM.CNF couldn't be read/parsed
    crc: str | None  # None if the boot ELF couldn't be extracted/hashed


def guess_title_from_filename(path: Path) -> str:
    name = path.stem
    name = _TITLE_CLEANUP_RE.sub("", name)
    return re.sub(r"[._]+", " ", name).strip()


def scan_library_folders(folders: list[Path]) -> list[ScannedGame]:
    games: list[ScannedGame] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        for iso_path in sorted(folder.rglob("*.iso")):
            info = read_game_info(iso_path)
            games.append(
                ScannedGame(
                    path=iso_path,
                    guessed_title=guess_title_from_filename(iso_path),
                    serial=info.serial,
                    crc=info.crc,
                )
            )
    return games
