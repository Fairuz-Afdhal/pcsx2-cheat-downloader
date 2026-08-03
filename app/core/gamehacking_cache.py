"""Persistent local cache of gamehacking.org results the user has actually looked up.

This is NOT a bulk mirror of their catalog - it only ever stores the search query / game_id
a user explicitly searched or fetched (via the single-game picker or a batch install), so
re-processing games already looked up doesn't need another round trip. Nothing is ever
fetched speculatively just to populate this cache.
"""
import json
from pathlib import Path

from .settings import default_config_dir


def _cache_path(config_dir: Path | None = None) -> Path:
    return (config_dir or default_config_dir()) / "gamehacking_cache.json"


def load_gamehacking_cache(config_dir: Path | None = None) -> dict:
    path = _cache_path(config_dir)
    if not path.exists():
        return {"searches": {}, "exports": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"searches": {}, "exports": {}}
    data.setdefault("searches", {})
    data.setdefault("exports", {})
    return data


def save_gamehacking_cache(cache: dict, config_dir: Path | None = None) -> None:
    path = _cache_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache), encoding="utf-8")
