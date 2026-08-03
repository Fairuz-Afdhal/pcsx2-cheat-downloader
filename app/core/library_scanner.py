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


def scan_library_folders(folders: list[Path], cache: dict | None = None) -> list[ScannedGame]:
    """Scan for .iso files, reading serial/CRC from each. If `cache` is given (see
    scan_cache.py), entries whose path/mtime/size are unchanged since the last scan are
    reused instead of re-reading the ISO, and it's updated in place with fresh entries."""
    games: list[ScannedGame] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        for iso_path in sorted(folder.rglob("*.iso")):
            serial, crc = _serial_and_crc(iso_path, cache)
            games.append(
                ScannedGame(
                    path=iso_path,
                    guessed_title=guess_title_from_filename(iso_path),
                    serial=serial,
                    crc=crc,
                )
            )
    return games


def _serial_and_crc(iso_path: Path, cache: dict | None) -> tuple[str | None, str | None]:
    if cache is None:
        info = read_game_info(iso_path)
        return info.serial, info.crc

    key = str(iso_path.resolve())
    stat = iso_path.stat()
    cached = cache.get(key)
    if cached and cached.get("mtime") == stat.st_mtime and cached.get("size") == stat.st_size:
        return cached.get("serial"), cached.get("crc")

    info = read_game_info(iso_path)
    cache[key] = {"mtime": stat.st_mtime, "size": stat.st_size, "serial": info.serial, "crc": info.crc}
    return info.serial, info.crc
