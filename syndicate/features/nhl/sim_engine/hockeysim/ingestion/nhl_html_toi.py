"""Power-play / short-handed ice time from the league's per-game Time On Ice HTML reports.

WHY `[2026-12-25, lane nhl-html-toi]`: the stats-REST `skater/timeonice` report that
`NhlWebIngestClient.special_teams_toi` reads started answering 400 "Unsupported request" on or about
2026-12-17, so every lineup after it silently fell back to the positional PP shape. The public per-game
Time On Ice reports (`.../scores/htmlreports/<season>/TH<gg>.HTM` home, `TV<gg>.HTM` visitor) carry the
same PP and SH totals per player. They name a player by jersey number, so ids come from the boxscore.

LOAD BRANCH: ON unless `SYNDICATE_NHL_HTML_TOI` is off/0/false/no (absent = ON), so a code-only load needs no env change.
On `main` (PR 432) the default is off.
"""
from __future__ import annotations

import html as _html
import os
import re
from typing import Dict, Optional, Tuple

HTML_TOI_ENV = "SYNDICATE_NHL_HTML_TOI"
_BASE = "https://www.nhl.com/scores/htmlreports"


def html_toi_enabled() -> bool:
    return str(os.getenv(HTML_TOI_ENV, "") or "").strip().lower() not in {"0", "off", "false", "no"}


def report_url(game_id: str, side: str) -> Optional[str]:
    """`side` is "home" (TH) or "away" (TV). game id 2026020500 -> .../20262027/TV020500.HTM"""
    gid = str(game_id)
    if len(gid) != 10 or not gid.isdigit():
        return None
    year = int(gid[:4])
    return f"{_BASE}/{year}{year + 1}/{'TH' if side == 'home' else 'TV'}{gid[4:]}.HTM"


def _secs(text: str) -> Optional[int]:
    m = re.fullmatch(r"\s*(\d+):(\d{2})\s*", text or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


_HEADING = re.compile(r'class="playerHeading[^"]*"[^>]*>\s*(\d+)\s+([^<]+?)\s*</td>', re.S)
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def parse_toi_report(text: str) -> Dict[int, Tuple[str, int, int, int]]:
    """``{sweater_number: (name, pp_seconds, sh_seconds, total_seconds)}`` from one team's report.

    Each player block ends in a bold ``TOT`` row: SHF, AVG, TOI, EV TOT, PP TOT, SH TOT. A block with no
    such row (a goalie who never left the net still has one; a scratch has none) is skipped.
    """
    text = _html.unescape(text or "").replace("\xa0", " ")
    heads = list(_HEADING.finditer(text))
    out: Dict[int, Tuple[str, int, int, int]] = {}
    for i, h in enumerate(heads):
        block = text[h.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        for row in _ROW.findall(block):
            cells = [re.sub(r"<[^>]+>", "", c).strip() for c in _CELL.findall(row)]
            if len(cells) == 7 and cells[0] == "TOT":
                toi, pp, sh = _secs(cells[3]), _secs(cells[5]), _secs(cells[6])
                if toi is not None and pp is not None and sh is not None:
                    out[int(h.group(1))] = (re.sub(r"\s+", " ", h.group(2)).strip(), pp, sh, toi)
                break
    return out


def special_teams_from_reports(box: Dict, home_text: str, away_text: str) -> Dict[int, Tuple[float, float]]:
    """``{player_id: (pp_seconds, sh_seconds)}`` for both teams of one game, ids from the boxscore."""
    out: Dict[int, Tuple[float, float]] = {}
    pbg = (box or {}).get("playerByGameStats") or {}
    for side, text in (("homeTeam", home_text), ("awayTeam", away_text)):
        rows = parse_toi_report(text)
        if not rows:
            continue
        for group in ("forwards", "defense"):
            for p in (pbg.get(side) or {}).get(group) or []:
                num, pid = p.get("sweaterNumber"), p.get("playerId")
                if num is None or pid is None or int(num) not in rows:
                    continue
                _name, pp, sh, _toi = rows[int(num)]
                out[int(pid)] = (float(pp), float(sh))
    return out
