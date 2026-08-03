"""Opens .iso, .bin/.cue, and .chd disc images uniformly as a pycdlib filesystem.

.bin/.cue rips store raw CD sectors (sync/header/ECC bytes wrapped around each 2048-byte
data payload) rather than the plain logical sectors pycdlib expects from a .iso. RawBinView
presents a .bin as that plain logical stream by stripping the wrapper bytes on the fly, based
on the sector layout described in the matching .cue file, so pycdlib can traverse it exactly
like a normal ISO9660 image without us reimplementing filesystem parsing.

.chd (MAME/RetroArch's compressed disc format) has no public pure-Python reader, so it's
handled by shelling out to `chdman extractcd` to decompress it to a temporary .bin/.cue pair
first, then reading that the same way. Requires chdman to be installed and on PATH, or its
path configured in Settings.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

import pycdlib


class RawBinView:
    """File-like wrapper presenting a raw CD .bin dump as a plain 2048-byte-sector logical
    stream by skipping each raw sector's sync/header/ECC bytes on every read."""

    def __init__(self, bin_path: Path, sector_size: int, header_offset: int, data_size: int = 2048):
        self._f = open(bin_path, "rb")
        self.sector_size = sector_size
        self.header_offset = header_offset
        self.data_size = data_size
        self._pos = 0

    def _logical_size(self) -> int:
        self._f.seek(0, 2)
        raw_size = self._f.tell()
        return (raw_size // self.sector_size) * self.data_size

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self._pos = offset
        elif whence == 1:
            self._pos += offset
        elif whence == 2:
            self._pos = self._logical_size() + offset
        return self._pos

    def tell(self) -> int:
        return self._pos

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            size = max(0, self._logical_size() - self._pos)
        result = bytearray()
        remaining = size
        pos = self._pos
        while remaining > 0:
            sector_index, sector_offset = divmod(pos, self.data_size)
            raw_offset = sector_index * self.sector_size + self.header_offset + sector_offset
            self._f.seek(raw_offset)
            chunk = self._f.read(min(remaining, self.data_size - sector_offset))
            if not chunk:
                break
            result.extend(chunk)
            remaining -= len(chunk)
            pos += len(chunk)
        self._pos = pos
        return bytes(result)

    def close(self) -> None:
        self._f.close()


def _parse_cue(cue_path: Path) -> tuple[Path, str] | None:
    """Returns (bin_path, track_mode) for the first track described in the .cue sheet."""
    bin_file = None
    mode = None
    for line in cue_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        stripped = line.strip()
        upper = stripped.upper()
        if upper.startswith("FILE") and bin_file is None:
            parts = stripped.split('"')
            if len(parts) >= 2:
                bin_file = parts[1]
        elif upper.startswith("TRACK") and mode is None:
            tokens = stripped.split()
            if len(tokens) >= 3:
                mode = tokens[2].upper()
    if not bin_file or not mode:
        return None
    return cue_path.parent / bin_file, mode


def _sector_layout_for_mode(mode: str) -> tuple[int, int] | None:
    """Returns (sector_size, header_offset) for a cue TRACK mode string (e.g.
    'MODE2/2352'). Assumes Form 1 sub-mode for MODE2 tracks, which is standard for
    PS1/PS2 data discs - the ISO9660 filesystem and boot ELF always live in Form 1 sectors."""
    sector_size = 2352
    if "/" in mode:
        try:
            sector_size = int(mode.split("/")[1])
        except ValueError:
            pass
    if mode.startswith("MODE1"):
        return sector_size, 16
    if mode.startswith("MODE2"):
        return sector_size, 24
    return None  # AUDIO or an unrecognized mode - not a data track we can read


def find_chdman(configured_path: str = "") -> str | None:
    if configured_path and Path(configured_path).exists():
        return configured_path
    return shutil.which("chdman")


class DiscImage:
    """Context manager yielding an opened pycdlib.PyCdlib for a .iso, .bin/.cue, or .chd
    path - or None if it couldn't be opened (unsupported/corrupt file, or chdman missing
    for a .chd). Handles its own temp-file/handle cleanup on exit."""

    def __init__(self, path: Path, chdman_path: str = ""):
        self.path = path
        self.chdman_path = chdman_path
        self._iso: pycdlib.PyCdlib | None = None
        self._bin_view: RawBinView | None = None
        self._temp_dir: tempfile.TemporaryDirectory | None = None

    def __enter__(self):
        suffix = self.path.suffix.lower()
        try:
            if suffix == ".iso":
                self._iso = pycdlib.PyCdlib()
                self._iso.open(str(self.path))
            elif suffix == ".cue":
                self._iso = self._open_cue(self.path)
            elif suffix == ".chd":
                self._iso = self._open_chd(self.path)
        except Exception:
            self._iso = None
        return self._iso

    def _open_cue(self, cue_path: Path):
        parsed = _parse_cue(cue_path)
        if not parsed:
            return None
        bin_path, mode = parsed
        if not bin_path.exists():
            return None
        layout = _sector_layout_for_mode(mode)
        if not layout:
            return None
        sector_size, header_offset = layout
        self._bin_view = RawBinView(bin_path, sector_size, header_offset)
        iso = pycdlib.PyCdlib()
        iso.open_fp(self._bin_view)
        return iso

    def _open_chd(self, chd_path: Path):
        chdman = find_chdman(self.chdman_path)
        if not chdman:
            return None
        self._temp_dir = tempfile.TemporaryDirectory(prefix="pcsx2cd_")
        temp_cue = Path(self._temp_dir.name) / "extracted.cue"
        temp_bin = Path(self._temp_dir.name) / "extracted.bin"
        result = subprocess.run(
            [chdman, "extractcd", "-i", str(chd_path), "-o", str(temp_cue), "-ob", str(temp_bin)],
            capture_output=True,
            timeout=600,
        )
        if result.returncode != 0 or not temp_cue.exists():
            return None
        return self._open_cue(temp_cue)

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._iso is not None:
            try:
                self._iso.close()
            except Exception:
                pass
        if self._bin_view is not None:
            self._bin_view.close()
        if self._temp_dir is not None:
            self._temp_dir.cleanup()
