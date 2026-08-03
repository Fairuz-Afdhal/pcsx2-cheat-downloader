"""Caches per-ISO serial/CRC by path+mtime+size so re-scanning a library doesn't have to
re-open every ISO each time - only files that are new or have changed get re-read."""
import json
from pathlib import Path

from .settings import default_config_dir


def _cache_path(config_dir: Path | None = None) -> Path:
    return (config_dir or default_config_dir()) / "scan_cache.json"


def load_scan_cache(config_dir: Path | None = None) -> dict:
    path = _cache_path(config_dir)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_scan_cache(cache: dict, config_dir: Path | None = None) -> None:
    path = _cache_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache), encoding="utf-8")
