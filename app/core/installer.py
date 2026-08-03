"""Writes generated pnach content into the configured PCSX2 cheats folder."""
from pathlib import Path


class InstallConflict(Exception):
    """Raised when a pnach for this CRC already exists and overwrite wasn't confirmed."""


def install_pnach(cheats_folder: Path, crc: str, content: str, overwrite: bool = False) -> tuple[Path, Path | None]:
    """Write pnach content to <cheats_folder>/<CRC>.pnach. Raises InstallConflict if it
    already exists and overwrite is False. When overwriting, the previous file is renamed
    to <CRC>.pnach.bak first (overwriting any earlier backup) rather than discarded, so a
    bad reinstall is a one-click revert. Returns (installed_path, backup_path_or_None)."""
    cheats_folder.mkdir(parents=True, exist_ok=True)
    target = cheats_folder / f"{crc}.pnach"
    backup: Path | None = None
    if target.exists():
        if not overwrite:
            raise InstallConflict(f"{target} already exists")
        backup = target.with_suffix(target.suffix + ".bak")
        target.replace(backup)
    target.write_text(content, encoding="utf-8")
    return target, backup
