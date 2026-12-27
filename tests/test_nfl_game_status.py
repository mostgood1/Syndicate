import importlib.util
import json
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("build_nfl_game_status", SCRIPTS / "build_nfl_game_status.py")
bs = importlib.util.module_from_spec(spec); spec.loader.exec_module(bs)


def _ath(name, pid="1"):
    return {"id": pid, "displayName": name}


def _scoreboard(indoor=False):
    comp = {"venue": {"fullName": "Test Field", "indoor": indoor}, "neutralSite": False,
            "competitors": [{"homeAway": "home", "team": {"abbreviation": "DET", "displayName": "Detroit Lions"}},
                            {"homeAway": "away", "team": {"abbreviation": "WSH", "displayName": "Washington Commanders"}}]}
    return {"week": {"number": 17}, "season": {"type": 2, "year": 2026},
            "events": [{"id": "9", "date": "2099-01-03T18:00Z", "status": {"type": {"name": "STATUS_SCHEDULED"}}, "competitions": [comp]}]}


def _feed(inactive=False):
    ent = [{"status": "Out", "date": "2099-01-01T10:00Z", "athlete": _ath("Amon-Ra St. Brown"), "details": {"type": "Ribs", "fantasyStatus": {"abbreviation": "OUT"}}},
           {"status": "Questionable", "date": "2099-01-01T10:00Z", "athlete": _ath("Jack Campbell", "2"), "details": {"type": "Knee"}},
           {"status": "Out", "date": "2099-01-01T10:00Z", "athlete": _ath("Sam Reserve", "3"), "details": {"fantasyStatus": {"abbreviation": "IR"}}}]
    if inactive:
        ent.append({"status": "Out", "date": "2099-01-03T14:00Z", "athlete": _ath("Healthy Scratch", "4"), "details": {"fantasyStatus": {"abbreviation": "INACTIVE"}}})
    return {"timestamp": "x", "injuries": [{"displayName": "Detroit Lions", "injuries": ent}, {"displayName": "Washington Commanders", "injuries": []}]}


INJ = "season,team,week,full_name,position,report_status,report_primary_injury\n2026,DET,17,Amon-Ra St Brown,WR,Out,Ribs\n"
ROS = "team,week,status,status_description_abbr,full_name,position\nDET,17,RES,R01,Sam Reserve,LB\nDET,17,RES,R01,Roster Only,OL\n"


def _run(monkeypatch, tmp_path, inactive=False, indoor=True):
    def fake_get(url):
        if "scoreboard?week=" in url:
            return json.dumps({"events": []}).encode()
        return json.dumps(_scoreboard(indoor) if "scoreboard" in url else _feed(inactive)).encode()

    def fake_cached(path, url, age):
        return (INJ if "injuries" in str(path) else ROS).encode()
    monkeypatch.setattr(bs, "get", fake_get); monkeypatch.setattr(bs, "cached", fake_cached); monkeypatch.setattr(bs, "PAUSE", 0)
    out = tmp_path / "nfl_status.json"
    assert bs.main(["--out", str(out), "--now", "2099-01-02T12:00:00Z", "--no-weather"]) == 0
    return json.loads(out.read_text())


def test_two_sources_must_agree_and_reserve_and_inactives(monkeypatch, tmp_path):
    d = _run(monkeypatch, tmp_path)
    t = d["games"]["WSH @ DET"]["teams"]["DET"]
    by = {i["name"]: i for i in t["injuries"]}
    assert by["Amon-Ra St. Brown"]["confirmed"] is True                    # nflverse + ESPN both Out
    assert by["Jack Campbell"]["confirmed"] is False and by["Jack Campbell"]["nflverse"] is None
    assert by["Sam Reserve"]["list"] == "reserve" and by["Sam Reserve"]["confirmed"] is True
    assert by["Roster Only"]["confirmed"] is False                          # reserve list from one source only
    assert t["inactives"] is None                                           # not announced yet, not an empty list
    assert d["games"]["WSH @ DET"]["weather"]["status"] == "indoor"
    assert d["abbr_map"]["WSH"] == "WAS"


def test_inactives_announced(monkeypatch, tmp_path):
    d = _run(monkeypatch, tmp_path, inactive=True)
    assert d["games"]["WSH @ DET"]["teams"]["DET"]["inactives"] == ["Healthy Scratch"]
    assert d["games"]["WSH @ DET"]["teams"]["WSH"]["inactives"] is None

