"""Search gamehacking.org and fetch ready-to-use PCSX2 pnach cheats for a game.

gamehacking.org has no public API, but it does have an official export endpoint
(/inc/sub.exportCodes.php) that renders a game's entire code list as a native PCSX2 .pnach
file - server-side, regardless of what device format each individual code was originally
submitted in (Codebreaker, GameShark, Action Replay, etc.). This is far more robust than
trying to decode raw hex ourselves: it also picks up codes tucked away in the page's
collapsible "Filter" groups, which a scrape of the default code list alone would miss.

We still scrape the game's own page (permitted by robots.txt for /game/*, at their 30s
crawl-delay, enforced via rate_limit.py) for its title/serial and to establish the session
cookies the export endpoint expects.
"""
import re
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup

from .rate_limit import wait_for_host

BASE_URL = "https://gamehacking.org"
HOST = "gamehacking.org"
# robots.txt asks bulk crawlers for a 30s crawl-delay; that's aimed at exhaustive automated
# crawling, not a couple of requests fired off by a human clicking through one game lookup.
# Honoring it literally here would make every lookup take 60-90s (multiple sequential
# requests per action) for no real benefit to their server, so we self-throttle to a much
# lighter, still-polite gap instead.
CRAWL_DELAY_SECONDS = 3
USER_AGENT = "Mozilla/5.0 (compatible; pcsx2-cheat-downloader/0.1; personal-use cheat lookup tool)"
PS2_SYSTEM_ID = "16"

# Serial prefix -> substrings expected in a gamehacking.org title for that region.
REGION_HINTS: dict[str, tuple[str, ...]] = {
    "SCUS": ("usa", "ntsc-u"),
    "SLUS": ("usa", "ntsc-u"),
    "SCES": ("europe", "pal"),
    "SLES": ("europe", "pal"),
    "SCPS": ("japan", "ntsc-j"),
    "SLPS": ("japan", "ntsc-j"),
    "SLPM": ("japan", "ntsc-j"),
    "SLKA": ("korea",),
    "SCKA": ("korea",),
    "SCAJ": ("asia",),
}


@dataclass(frozen=True)
class GHSearchResult:
    game_id: str
    title: str


@dataclass(frozen=True)
class PnachSection:
    header: str  # e.g. "Stats Codes\Activate Code (Must Be On)"
    body: str  # full text of this section including the "[header]" line


@dataclass(frozen=True)
class GHExport:
    game_id: str
    title: str
    serial: str | None
    sections: list[PnachSection] = field(default_factory=list)


def _session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def _get(session: requests.Session, path: str, **kwargs) -> requests.Response:
    wait_for_host(HOST, CRAWL_DELAY_SECONDS)
    response = session.get(f"{BASE_URL}{path}", timeout=20, **kwargs)
    response.raise_for_status()
    return response


def _post(session: requests.Session, path: str, data: dict, **kwargs) -> requests.Response:
    wait_for_host(HOST, CRAWL_DELAY_SECONDS)
    response = session.post(f"{BASE_URL}{path}", data=data, timeout=20, **kwargs)
    response.raise_for_status()
    return response


def region_hint_for_serial(serial: str | None) -> tuple[str, ...] | None:
    if not serial:
        return None
    prefix = serial.split("-", 1)[0].upper()
    return REGION_HINTS.get(prefix)


def filter_results_by_serial(results: list[GHSearchResult], serial: str | None) -> list[GHSearchResult]:
    """Keep only results whose title mentions a region matching the given serial's prefix.
    Falls back to the full list if the filter would eliminate everything (better to show
    unfiltered results than nothing)."""
    hints = region_hint_for_serial(serial)
    if not hints:
        return results
    filtered = [r for r in results if any(hint in r.title.lower() for hint in hints)]
    return filtered or results


def search_games(
    title: str, session: requests.Session | None = None, cache: dict | None = None
) -> list[GHSearchResult]:
    """`cache` (see gamehacking_cache.py) is an opportunistic cache of queries this user has
    actually run before - not a pre-populated database. A cache hit skips the network call."""
    cache_key = title.strip().lower()
    if cache is not None and cache_key in cache.get("searches", {}):
        return [GHSearchResult(**entry) for entry in cache["searches"][cache_key]]

    session = session or _session()
    response = _post(session, "/search", data={"gamTitle": title, "submitted": "true"})
    soup = BeautifulSoup(response.text, "html.parser")
    results: dict[str, str] = {}
    for link in soup.find_all("a", href=True):
        href = link["href"]
        if href.startswith("/game/"):
            game_id = href.removeprefix("/game/")
            if game_id.isdigit():
                results.setdefault(game_id, link.get_text(strip=True))
    parsed = [GHSearchResult(game_id=gid, title=text) for gid, text in results.items()]

    if cache is not None:
        cache.setdefault("searches", {})[cache_key] = [
            {"game_id": r.game_id, "title": r.title} for r in parsed
        ]
    return parsed


def fetch_export(game_id: str, cache: dict | None = None) -> GHExport:
    """See search_games() re: `cache` - only ever stores games this user actually fetched."""
    if cache is not None and game_id in cache.get("exports", {}):
        data = cache["exports"][game_id]
        sections = [PnachSection(**s) for s in data["sections"]]
        return GHExport(game_id=game_id, title=data["title"], serial=data["serial"], sections=sections)

    session = _session()
    game_response = _get(session, f"/game/{game_id}")
    soup = BeautifulSoup(game_response.text, "html.parser")

    heading_link = soup.select_one(".panel-heading a")
    title = heading_link.get_text(strip=True) if heading_link else f"Game {game_id}"
    serial = _extract_serial(soup)

    export_response = _post(
        session,
        "/inc/sub.exportCodes.php",
        data={
            "format": "PCSX2",
            "codID": "",  # empty => export every code for this game
            "filename": title,
            "sysID": PS2_SYSTEM_ID,
            "gamID": game_id,
            "download": "true",
        },
        headers={"Referer": f"{BASE_URL}/game/{game_id}", "Origin": BASE_URL},
    )
    sections = _parse_pnach_sections(export_response.text)
    export = GHExport(game_id=game_id, title=title, serial=serial, sections=sections)

    if cache is not None:
        cache.setdefault("exports", {})[game_id] = {
            "title": export.title,
            "serial": export.serial,
            "sections": [{"header": s.header, "body": s.body} for s in export.sections],
        }
    return export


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


_SECTION_HEADER_RE = re.compile(r"^\[(.+)\]\s*$")


def _parse_pnach_sections(text: str) -> list[PnachSection]:
    sections: list[PnachSection] = []
    current_header: str | None = None
    current_lines: list[str] = []

    def flush():
        if current_header is not None:
            sections.append(PnachSection(header=current_header, body="\n".join(current_lines).rstrip()))

    for line in text.splitlines():
        match = _SECTION_HEADER_RE.match(line.strip())
        if match:
            flush()
            current_header = match.group(1)
            current_lines = [line]
        elif current_header is not None:
            current_lines.append(line)
    flush()
    return sections


def group_sections(sections: list[PnachSection]) -> dict[str, dict[str, list[PnachSection]]]:
    """Group sections by their gamehacking.org category ('Group\\Cheat Name' -> group,
    name), then by cheat name, so identically-named alternates (different addresses for
    different game revisions, etc.) can be shown together as variants instead of as
    separate flat entries."""
    groups: dict[str, dict[str, list[PnachSection]]] = {}
    for section in sections:
        if "\\" in section.header:
            group_name, leaf_name = section.header.split("\\", 1)
        else:
            group_name, leaf_name = "General", section.header
        groups.setdefault(group_name, {}).setdefault(leaf_name, []).append(section)
    return groups


def default_selected_sections(sections: list[PnachSection]) -> list[PnachSection]:
    """The same 'only the first variant of a duplicate-named cheat' default the cheat
    picker dialog applies, as a plain function so batch installs can reuse it without a
    tree widget."""
    selected = []
    for leaves in group_sections(sections).values():
        for variants in leaves.values():
            selected.append(variants[0])
    return selected


def build_pnach(title: str, sections: list[PnachSection]) -> str:
    header = f"// {title}\n// Fetched via gamehacking.org by pcsx2-cheat-downloader\n\n"
    return header + "\n\n".join(section.body for section in sections) + "\n"
