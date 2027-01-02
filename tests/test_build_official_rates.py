import sys
sys.path.insert(0, "scripts")
import build_official_rates as b


def game(i, crew, fouls):
    return {"game_id": str(i), "game_start_utc": "2026-12-%02d" % i, "officials": crew, "fouls_total": fouls, "fta_total": 40,
            "poss_est": 100, "points_total": 200}


def test_only_earlier_games_count():
    gs = [game(i, "A|B", 40) for i in range(1, 11)] + [game(11, "C|D", 30)] * 1
    gs += [game(12, "A|B", 60)]
    r = {x["game_id"]: x for x in b.rates(gs, "nba", 10)}
    assert r["11"]["crew_fouls_total_vs_league"] == ""      # C and D have no earlier games
    assert r["12"]["crew_n_min"] == 10
    # A and B averaged 40 over 10 games; league mean then = (10*40+30)/11, so the gap is positive and uses NOTHING from game 12
    assert round(r["12"]["crew_fouls_total_vs_league"], 3) == round(40 - (10 * 40 + 30) / 11, 3)
