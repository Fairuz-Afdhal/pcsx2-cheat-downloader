"""Normalization for PS2 game serial numbers.

PS2 serials appear in several equivalent forms depending on the source:
  - Raw BOOT2 line from SYSTEM.CNF:  SLUS_204.04  (underscore, dot before last 2 digits)
  - Cheat DB README tables:          SLUS-20404   (dash, no dot, zero-padded to 5 digits)
  - Occasionally already dashed with dot: SLUS-204.04

We normalize everything to the README-table form: "<PREFIX>-<5 digits>", e.g. "SLUS-20404".
"""
import re

_SERIAL_RE = re.compile(r"([A-Z]{4})[_-](\d{3})\.?(\d{2})")


def normalize_serial(raw: str) -> str | None:
    """Normalize a raw serial string to '<PREFIX>-<5digits>' form, or None if unparseable."""
    if not raw:
        return None
    match = _SERIAL_RE.search(raw.strip().upper())
    if not match:
        return None
    prefix, first, second = match.groups()
    return f"{prefix}-{first}{second}"
