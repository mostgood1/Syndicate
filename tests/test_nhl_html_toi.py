"""Per-game Time On Ice HTML reports as the PP/SH-minutes source `[lane nhl-html-toi]`."""
from __future__ import annotations

import json

from syndicate.features.nhl.sim_engine.hockeysim.ingestion import lineups as lu
from syndicate.features.nhl.sim_engine.hockeysim.ingestion import nhl_html_toi as h
from syndicate.features.nhl.sim_engine.hockeysim.ingestion.nhl_web import NhlWebIngestClient


def _player(num, name, toi, pp, sh):
    row = lambda *c: "<tr>" + "".join(f'<td class="x" align="center">{v}</td>' for v in c) + "</tr>"
    return (f'<tr><td class="playerHeading + border" colspan="8">{num} {name}</td></tr>'
            + row("1", "1", "00:30", "00:30", "00:30", "00:00", "00:00")
            + row("TOT", "9", "00:40", toi, "10:00", pp, sh))


HTML = "<table>" + _player(3, "MOORE, IAN", "19:37", "03:32", "01:31") + _player(12, "COLANGELO, SAM", "11:15", "00:00", "00:00") + "</table>"
BOX = {"playerByGameStats": {"homeTeam": {"forwards": [{"playerId": 101, "sweaterNumber": 3}],
                                          "defense": [{"playerId": 102, "sweaterNumber": 12}]},
                             "awayTeam": {"forwards": [], "defense": []}}}


def test_parse_and_map_to_ids():
    rows = h.parse_toi_report(HTML)
    assert rows[3] == ("MOORE, IAN", 212, 91, 1177)
    assert h.special_teams_from_reports(BOX, HTML, "") == {101: (212.0, 91.0), 102: (0.0, 0.0)}


def test_report_url():
    assert h.report_url("2026020500", "away").endswith("/20262027/TV020500.HTM")
    assert h.report_url("2026020500", "home").endswith("/20262027/TH020500.HTM")
    assert h.report_url("bad", "home") is None


def test_on_unless_env_off(monkeypatch):
    monkeypatch.delenv(h.HTML_TOI_ENV, raising=False)
    assert h.html_toi_enabled()
    monkeypatch.setenv(h.HTML_TOI_ENV, "off")
    assert not h.html_toi_enabled()


def _client(tmp_path, monkeypatch, texts):
    c = NhlWebIngestClient(cache_dir=tmp_path, offline=False)
    (tmp_path / "boxscore_2026020500.json").write_text(json.dumps(BOX), encoding="utf-8")
    monkeypatch.setattr(c, "_get_text", lambda url: texts.get(url[-12:-4]))
    return c


def test_client_reads_caches_and_does_not_cache_failure(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch, {"TH020500": HTML, "TV020500": "<html></html>"})
    assert c.special_teams_toi_html("2026020500")[101] == (212.0, 91.0)
    assert (tmp_path / "html_toi_2026020500.json").exists()
    c2 = _client(tmp_path, monkeypatch, {})   # nothing reachable: the cached file still answers
    assert c2.special_teams_toi_html("2026020500")[101] == (212.0, 91.0)
    (tmp_path / "other").mkdir(exist_ok=True)
    c3 = _client(tmp_path / "other", monkeypatch, {})
    assert c3.special_teams_toi_html("2026020500") == {} and not (tmp_path / "other" / "html_toi_2026020500.json").exists()


def test_usage_reachability_off_differs_from_on(tmp_path, monkeypatch):
    """The stats report is dead (special_teams_toi returns {}); only the env switch puts PP minutes in."""
    players = [{"playerId": 101, "name": {"default": "A"}, "position": "C", "toi": "19:37"},
               {"playerId": 102, "name": {"default": "B"}, "position": "D", "toi": "11:15"}]
    box = {"gameDate": "2026-12-10", "homeTeam": {"abbrev": "MTL"}, "awayTeam": {"abbrev": "BOS"},
           "playerByGameStats": {"homeTeam": {"forwards": [dict(players[0], sweaterNumber=3)],
                                              "defense": [dict(players[1], sweaterNumber=12)], "goalies": []},
                                 "awayTeam": {"forwards": [], "defense": [], "goalies": []}}}
    (tmp_path / "boxscore_2026020500.json").write_text(json.dumps(box), encoding="utf-8")

    def make():
        c = NhlWebIngestClient(cache_dir=tmp_path, offline=False)
        c.recent_finished_game_ids = lambda *a, **k: ["2026020500"]
        c.special_teams_toi = lambda *a, **k: {}
        monkeypatch.setattr(c, "_get_text", lambda url: HTML if "TH" in url else "<html></html>")
        return c

    monkeypatch.setenv(h.HTML_TOI_ENV, "off")
    off_c = make()
    off = {r["player_id"]: r for r in lu.build_team_usage(off_c, "MTL", date="2026-12-20")}
    assert "pp_toi_total" not in off[101] and off_c.pp_toi_counts["covered"] == 0
    monkeypatch.delenv(h.HTML_TOI_ENV, raising=False)
    on_c = make()
    on = {r["player_id"]: r for r in lu.build_team_usage(on_c, "MTL", date="2026-12-20")}
    assert on[101]["pp_toi_total"] == 212 / 60.0 and on[101]["sh_toi_total"] == 91 / 60.0
    assert on_c.pp_toi_counts["covered"] == 1 and on_c.pp_toi_counts["html"] == 1
