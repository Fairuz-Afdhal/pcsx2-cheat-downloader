"""Writes generated pnach content into the configured PCSX2 cheats folder."""
from pathlib import Path


class InstallConflict(Exception):
    """Raised when a pnach for this game already exists and overwrite wasn't confirmed."""


def pnach_filename(serial: str | None, crc: str) -> str:
    """PCSX2's current (Qt) pnach naming convention: <Serial>_<CRC>.pnach. Falls back to
    just <CRC>.pnach if the serial couldn't be detected."""
    return f"{serial}_{crc}.pnach" if serial else f"{crc}.pnach"


def install_pnach(
    cheats_folder: Path, serial: str | None, crc: str, content: str, overwrite: bool = False
) -> tuple[Path, Path | None]:
    """Write pnach content to <cheats_folder>/<Serial>_<CRC>.pnach. Raises InstallConflict
    if it already exists and overwrite is False. When overwriting, the previous file is
    renamed to <name>.pnach.bak first (overwriting any earlier backup) rather than
    discarded, so a bad reinstall is a one-click revert. Returns (installed_path, backup_path_or_None)."""
    cheats_folder.mkdir(parents=True, exist_ok=True)
    target = cheats_folder / pnach_filename(serial, crc)
    backup: Path | None = None
    if target.exists():
        if not overwrite:
            raise InstallConflict(f"{target} already exists")
        backup = target.with_suffix(target.suffix + ".bak")
        target.replace(backup)
    target.write_text(content, encoding="utf-8")
    return target, backup


def uninstall_pnach(cheats_folder: Path, serial: str | None, crc: str) -> Path | None:
    """Removes <cheats_folder>/<Serial>_<CRC>.pnach if present, backing it up to
    <name>.pnach.bak first (overwriting any earlier backup) rather than deleting it
    outright. Returns the backup path, or None if there was no installed file to remove."""
    target = cheats_folder / pnach_filename(serial, crc)
    if not target.exists():
        return None
    backup = target.with_suffix(target.suffix + ".bak")
    target.replace(backup)
    return backup
