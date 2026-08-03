"""Scans folders for PS2 disc images (.iso/.bin+.cue/.chd) and extracts a serial + CRC +
guessed title for each."""
import re
from dataclasses import dataclass
from pathlib import Path

from .iso_reader import read_game_info

_TITLE_CLEANUP_RE = re.compile(r"[\[\(][^\]\)]*[\]\)]")  # strip "(USA)", "[SLUS-20404]" tags
_DISC_IMAGE_GLOBS = ("*.iso", "*.cue", "*.chd")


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


def scan_library_folders(folders: list[Path], cache: dict | None = None, chdman_path: str = "") -> list[ScannedGame]:
    """Scan for disc images, reading serial/CRC from each. If `cache` is given (see
    scan_cache.py), entries whose path/mtime/size are unchanged since the last scan are
    reused instead of re-reading the image, and it's updated in place with fresh entries.
    A .cue's paired .bin is read through the .cue entry, not listed separately - only the
    glob patterns below produce top-level entries, and .bin isn't among them."""
    games: list[ScannedGame] = []
    for folder in folders:
        if not folder.is_dir():
            continue
        disc_paths: list[Path] = []
        for pattern in _DISC_IMAGE_GLOBS:
            disc_paths.extend(folder.rglob(pattern))
        for disc_path in sorted(disc_paths):
            serial, crc = _serial_and_crc(disc_path, cache, chdman_path)
            games.append(
                ScannedGame(
                    path=disc_path,
                    guessed_title=guess_title_from_filename(disc_path),
                    serial=serial,
                    crc=crc,
                )
            )
    return games


def _serial_and_crc(disc_path: Path, cache: dict | None, chdman_path: str) -> tuple[str | None, str | None]:
    if cache is None:
        info = read_game_info(disc_path, chdman_path)
        return info.serial, info.crc

    key = str(disc_path.resolve())
    stat = disc_path.stat()
    cached = cache.get(key)
    if cached and cached.get("mtime") == stat.st_mtime and cached.get("size") == stat.st_size:
        return cached.get("serial"), cached.get("crc")

    info = read_game_info(disc_path, chdman_path)
    cache[key] = {"mtime": stat.st_mtime, "size": stat.st_size, "serial": info.serial, "crc": info.crc}
    return info.serial, info.crc
