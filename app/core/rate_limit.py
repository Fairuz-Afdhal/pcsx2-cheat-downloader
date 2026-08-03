"""Polite client-side rate limiting for scraping gamehacking.org.

Their robots.txt specifies `Crawl-delay: 30` for /system/ps2 and /game/* (neither path is
disallowed). We're not bulk-crawling — just fetching the specific page(s) a user looks up —
but we still space out consecutive requests to the same host to respect that delay.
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
