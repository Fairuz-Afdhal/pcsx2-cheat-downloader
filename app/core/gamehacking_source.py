"""Search and fetch PS2 cheat codes from gamehacking.org, converting them to PCSX2 .pnach.

gamehacking.org has no public API — this scrapes their HTML (permitted by robots.txt for
/system/ps2 and /game/*, subject to a 30s crawl-delay we enforce via rate_limit.py). We only
fetch pages a user explicitly looks up, never bulk-crawl the site.

Only "raw" (unencrypted) code formats convert cleanly to pnach's `patch=...,extended,...`
lines: Codebreaker v7+, Action Replay v2/GameShark v2, and GameShark v5+/Xploder v5+ are all
plain 32-bit address/value pairs. Older formats (CB1-6, AR1/GS1, GS3-4) use an XOR-style
encryption we don't decode, so codes in those formats are surfaced as unsupported rather than
silently mis-converted.
"""
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup

from .rate_limit import wait_for_host

BASE_URL = "https://gamehacking.org"
HOST = "gamehacking.org"
CRAWL_DELAY_SECONDS = 30
USER_AGENT = "pcsx2-cheat-downloader/0.1 (+https://github.com/) personal-use cheat lookup tool"

RAW_HEX_FORMATS = {
    "Codebreaker v7+",
    "Action Replay v2 / GameShark v2",
    "GameShark v5+ / Xploder v5+",
}


@dataclass(frozen=True)
class GHSearchResult:
    game_id: str
    title: str


@dataclass(frozen=True)
class GHCode:
    code_id: str
    name: str
    format_label: str
    lines: list[tuple[str, str]]  # (address, value) hex pairs, empty if format unsupported

    @property
    def is_supported(self) -> bool:
        return self.format_label in RAW_HEX_FORMATS and bool(self.lines)


@dataclass(frozen=True)
class GHGame:
    game_id: str
    title: str
    serial: str | None
    codes: list[GHCode] = field(default_factory=list)


def _get(path: str, **kwargs) -> requests.Response:
    wait_for_host(HOST, CRAWL_DELAY_SECONDS)
    response = requests.get(f"{BASE_URL}{path}", headers={"User-Agent": USER_AGENT}, timeout=20, **kwargs)
    response.raise_for_status()
    return response


def _post(path: str, data: dict, **kwargs) -> requests.Response:
    wait_for_host(HOST, CRAWL_DELAY_SECONDS)
    response = requests.post(f"{BASE_URL}{path}", data=data, headers={"User-Agent": USER_AGENT}, timeout=20, **kwargs)
    response.raise_for_status()
    return response


def search_games(title: str) -> list[GHSearchResult]:
    response = _post("/search", data={"gamTitle": title, "submitted": "true"})
    soup = BeautifulSoup(response.text, "html.parser")
    results: dict[str, str] = {}
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if href.startswith("/game/"):
            game_id = href.removeprefix("/game/")
            if game_id.isdigit():
                results.setdefault(game_id, link.get_text(strip=True))
    return [GHSearchResult(game_id=gid, title=text) for gid, text in results.items()]


def fetch_game(game_id: str) -> GHGame:
    response = _get(f"/game/{game_id}")
    soup = BeautifulSoup(response.text, "html.parser")

    heading_link = soup.select_one(".panel-heading a")
    title = heading_link.get_text(strip=True) if heading_link else f"Game {game_id}"

    serial = _extract_serial(soup)
    codes = _extract_codes(soup)

    return GHGame(game_id=game_id, title=title, serial=serial, codes=codes)


def _extract_serial(soup: BeautifulSoup) -> str | None:
    """The game-info table has a header row of <th>s (Languages, Size, CRC32, Region,
    Serial, ...) followed by one data row of <td>s in the same order."""
    for header_row in soup.find_all("tr"):
        headers = [th.get_text(strip=True).lower() for th in header_row.find_all("th")]
        if "serial" not in headers:
            continue
        data_row = header_row.find_next_sibling("tr")
        if data_row is None:
            continue
        cells = data_row.find_all("td")
        if len(cells) != len(headers):
            continue
        serial = cells[headers.index("serial")].get_text(strip=True)
        return serial or None
    return None


def _extract_codes(soup: BeautifulSoup) -> list[GHCode]:
    codes: list[GHCode] = []
    for checkbox in soup.find_all("input", attrs={"name": "codID[]"}):
        row = checkbox.find_parent("div", class_="row")
        if row is None:
            continue
        label = checkbox.find_parent("label")
        name = label.get_text(strip=True) if label else checkbox.get("value", "")

        format_div = row.find("div", class_="col-sm-3")
        format_small = format_div.find("small") if format_div else None
        format_label = format_small.get_text(strip=True) if format_small else ""

        pre = row.find("pre")
        lines = _parse_code_lines(pre.get_text() if pre else "")

        codes.append(
            GHCode(code_id=checkbox.get("value", ""), name=name, format_label=format_label, lines=lines)
        )
    return codes


def _parse_code_lines(text: str) -> list[tuple[str, str]]:
    lines: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        parts = raw_line.strip().split()
        if len(parts) != 2 or len(parts[0]) != 8 or len(parts[1]) != 8:
            return []  # malformed/unexpected shape -> treat whole code as unsupported
        try:
            int(parts[0], 16)
            int(parts[1], 16)
        except ValueError:
            return []
        lines.append((parts[0].upper(), parts[1].upper()))
    return lines


def build_pnach(game_title: str, codes: list[GHCode]) -> str:
    """Combine selected (supported) codes into pnach text. Caller filters to is_supported."""
    out = [f"gametitle={game_title}", ""]
    for code in codes:
        out.append(f"//{code.name}")
        for address, value in code.lines:
            out.append(f"patch=1,EE,{address},extended,{value}")
        out.append("")
    return "\n".join(out)
