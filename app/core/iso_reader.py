"""Extract a PS2 game's serial + CRC from a disc image by reading SYSTEM.CNF (ISO9660).

The CRC computed here matches PCSX2's own "Game CRC" (shown in its log on boot): it's
the zlib CRC32 of the boot ELF named in SYSTEM.CNF's BOOT2 line.
"""
import io
import re
import zlib
from dataclasses import dataclass
from pathlib import Path

from .disc_image import DiscImage
from .serial_utils import normalize_serial

_BOOT_LINE_PREFIX = "BOOT2"
_BOOT_PATH_RE = re.compile(r"BOOT2\s*=\s*cdrom0:\\?([^;]+)")


@dataclass(frozen=True)
class GameInfo:
    serial: str | None  # normalized, e.g. "SLUS-20404"
    crc: str | None  # upper-case 8-hex, e.g. "90A50A18"


def read_game_info(disc_path: Path, chdman_path: str = "") -> GameInfo:
    """Read serial + compute CRC for a PS2 disc image (.iso/.bin+.cue/.chd) in one pass.
    Returns GameInfo(None, None) on any failure (corrupt/non-PS2 image, unreadable file,
    missing chdman for a .chd, etc.)."""
    with DiscImage(disc_path, chdman_path) as iso:
        if iso is None:
            return GameInfo(None, None)
        try:
            system_cnf = _read_iso_file(iso, "/SYSTEM.CNF;1") or _read_iso_file(iso, "/SYSTEM.CNF")
            if not system_cnf:
                return GameInfo(None, None)
            text = system_cnf.decode("ascii", errors="ignore")

            serial = None
            boot_elf_path = None
            for line in text.splitlines():
                if line.strip().startswith(_BOOT_LINE_PREFIX):
                    serial = normalize_serial(line)
                    match = _BOOT_PATH_RE.search(line)
                    if match:
                        boot_elf_path = match.group(1).strip()

            crc = None
            if boot_elf_path:
                normalized_path = "/" + boot_elf_path.lstrip("/")
                elf_bytes = _read_iso_file(iso, normalized_path + ";1") or _read_iso_file(iso, normalized_path)
                if elf_bytes:
                    crc = f"{zlib.crc32(elf_bytes) & 0xFFFFFFFF:08X}"

            return GameInfo(serial=serial, crc=crc)
        except Exception:
            return GameInfo(None, None)


def _read_iso_file(iso, iso_path: str) -> bytes | None:
    buf = io.BytesIO()
    try:
        iso.get_file_from_iso_fp(buf, iso_path=iso_path)
        return buf.getvalue()
    except Exception:
        return None
