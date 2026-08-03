"""Polite client-side rate limiting for requests to gamehacking.org.

Spaces out consecutive requests to the same host so a burst of clicks doesn't hammer their
server, without imposing their bulk-crawler crawl-delay on interactive, human-driven lookups.
"""
import time

_last_request_at: dict[str, float] = {}


def wait_for_host(host: str, delay_seconds: float) -> None:
    last = _last_request_at.get(host)
    if last is not None:
        elapsed = time.monotonic() - last
        remaining = delay_seconds - elapsed
        if remaining > 0:
            time.sleep(remaining)
    _last_request_at[host] = time.monotonic()
