"""First-message numbers for a blowout-under trigger. Tooling only: reads, never writes to the live side.

Given one watcher row (or TRIGGER line fields) it returns, all at once:
  room      whole points the under can still take (line minus total, rounded down)
  pace      points per minute over the last 4 minutes of play (ESPN play-by-play), and what it adds for the time left
  similar   average and middle 80% of points still to come in past games with the same lead band, interpolated to the clock
            (evaluation's finish_table_v1, regulation only)
  prices    best under price at each book, Fanatics first (from the books dict given, or the live quote reader)
  leader    which team leads
Time left is computed here from the clock string and the league (men's half 20 min, women's quarter 10 min), never by hand.

usage:
  trigger_numbers.py --rows blowout_fwd_rows.jsonl [--finish-table path]     # test on logged rows, regulation at the trigger clock
"""
import json, math, os, re, sys, urllib.request

ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/%s/summary?event=%s"
LEAGUE = {"men": "mens-college-basketball", "women": "womens-college-basketball"}
PERIOD_LEN_S = {"men": 1200, "women": 600}      # the period the table's clock marks refer to
DEFAULT_TABLE = os.path.expanduser("~/endgame/finish_table_v1.json")


def clock_s(c):
    m, s = c.split(":") if ":" in c else ("0", c)
    return int(m) * 60 + float(s)


def band(lead):
    return "30+" if lead >= 30 else "%d-%d" % (lead // 5 * 5, lead // 5 * 5 + 4)


def load_table(path=DEFAULT_TABLE):
    return json.load(open(path))["sports"]


def finish_interp(table, sport, lead, left_s):
    """Average and p10/p90 of points to the end of regulation, interpolated between the table's clock marks."""
    t = table["ncaab" if sport == "men" else "wncaab"]["by_mark"]
    b = band(lead)
    pts = sorted(((int(m), v[b]) for m, v in t.items() if b in v), key=lambda x: x[0])
    mins = left_s / 60.0
    pts = [(0, {"mean": 0.0, "p10": 0.0, "p90": 0.0})] + pts
    for (m0, v0), (m1, v1) in zip(pts, pts[1:]):
        if m0 <= mins <= m1:
            f = (mins - m0) / (m1 - m0)
            return {k: round(v0[k] + f * (v1[k] - v0[k]), 1) for k in ("mean", "p10", "p90")} | {"n": v1["n"], "band": b}
    v = pts[-1][1]
    return {k: v[k] for k in ("mean", "p10", "p90")} | {"n": v["n"], "band": b, "clamped": True}


def _plays(event_id, sport):
    d = json.load(urllib.request.urlopen(ESPN % (LEAGUE[sport], event_id), timeout=20))
    return d["plays"]


def pace_last4(plays, period, left_s):
    """Points a minute over the 4 minutes of play before the given clock in that period (None if under 2 minutes of play)."""
    ref = None
    for p in plays:
        if p["period"]["number"] == period and clock_s(p["clock"]["displayValue"]) >= left_s:
            ref = p                              # last play at or before the trigger clock
    if ref is None:
        return None
    tot = ref["homeScore"] + ref["awayScore"]
    start = None
    for p in plays:
        if p["period"]["number"] == period and clock_s(p["clock"]["displayValue"]) >= left_s + 240:
            start = p
    if start is None:
        start = next((p for p in plays if p["period"]["number"] == period), None)
    if start is None:
        return None
    mins = (clock_s(start["clock"]["displayValue"]) - clock_s(ref["clock"]["displayValue"])) / 60.0
    if mins < 2:
        return None
    return round((tot - start["homeScore"] - start["awayScore"]) / mins, 2)


def leader_of(game):
    m = re.match(r"(.+?) (\d+) at (.+?) (\d+)$", game)
    a, asc, h, hsc = m.group(1), int(m.group(2)), m.group(3), int(m.group(4))
    return (a, "away") if asc > hsc else (h, "home")


def price_lines(books, order=("fanatics",)):
    """books: {book: {'line':..,'under':..}} -> 'Fanatics 166.5 -125; BetMGM 166.5 -110; ...' best (highest) under price per line."""
    names = sorted(books, key=lambda b: (b not in order, -books[b]["line"], -books[b]["under"], b))
    return "; ".join("%s %s %+d" % (b.title() if b != "betmgm" else "BetMGM", books[b]["line"], books[b]["under"]) for b in names)


def build(rec, sport, table, books=None, plays=None, period=None, left_s=None):
    left = left_s if left_s is not None else clock_s(rec["clock"])
    row = rec["row"]
    total = rec["score_total"]
    room = math.floor(row["line"] - total)
    who, side = leader_of(rec["game"])
    pace = pace_last4(plays, period, left) if plays is not None else None
    fin = finish_interp(table, sport, rec["lead"], left)
    out = {
        "game": rec["game"], "leader": who, "lead": rec["lead"], "clock": rec["clock"], "left_min": round(left / 60, 2),
        "line": row["line"], "price": row["under"], "book": row["book"], "room": room,
        "pace_per_min": pace, "pace_adds": None if pace is None else round(pace * left / 60, 1),
        "similar_mean": fin["mean"], "similar_p10": fin["p10"], "similar_p90": fin["p90"], "similar_n": fin["n"], "band": fin["band"],
        "prices": price_lines(books) if books else "%s %s %+d" % (row["book"], row["line"], row["under"]),
    }
    out["text"] = ("%s leads by %d, %s left, total %d. Under %s %+d at %s: %d points of room. Last 4 min pace %s a minute (adds %s). "
                   "Similar games (lead %s): %.1f more, middle 80%% %.1f to %.1f (n=%d). Prices: %s.") % (
        who, rec["lead"], rec["clock"], total, row["line"], row["under"], row["book"], room,
        "n/a" if pace is None else pace, "n/a" if pace is None else out["pace_adds"],
        fin["band"], fin["mean"], fin["p10"], fin["p90"], fin["n"], out["prices"])
    return out


def live_books(home, away, now=None, sport="men"):
    """Latest full-game total per sportsbook from the live quote files (read-only ssh), as {book: {'line','under'}}."""
    import time
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:0] = [here, os.path.join(here, "..")]
    saved = sys.argv
    sys.argv = [saved[0]] + (["women"] if sport == "women" else [])   # the watcher module reads its mode from argv at import
    try:
        import blowout_fwd_watch as w
    finally:
        sys.argv = saved
    norm_key = w.norm_key
    recs = w.read_quotes(now or time.time())
    bk = w.latest_by_book(recs, norm_key(home), norm_key(away))
    return {b: {"line": d["under"]["line"], "under": d["under"]["price"]} for b, d in bk.items()}


def live(event_id, sport, line_row):
    """Message numbers for a game that is on right now. line_row: the watcher's 'row' dict (book, line, under)."""
    d = json.load(urllib.request.urlopen(ESPN % (LEAGUE[sport], event_id), timeout=20))
    c = d["header"]["competitions"][0]
    comp = {t["homeAway"]: t for t in c["competitors"]}
    h, a = comp["home"], comp["away"]
    hs, as_ = int(h["score"]), int(a["score"])
    name = "%s %d at %s %d" % (a["team"]["displayName"], as_, h["team"]["displayName"], hs)
    rec = {"game": name, "clock": d["plays"][-1]["clock"]["displayValue"], "lead": abs(hs - as_), "score_total": hs + as_, "row": line_row}
    books = live_books(h["team"]["displayName"], a["team"]["displayName"], sport=sport)
    return build(rec, sport, load_table(), books=books, plays=d["plays"], period=d["plays"][-1]["period"]["number"])


def main():
    a = sys.argv[1:]
    if "--live" in a:   # --live EVENT_ID men|women BOOK LINE UNDER_PRICE
        i = a.index("--live")
        eid, sport, bk, line, pr = a[i + 1], a[i + 2], a[i + 3], float(a[i + 4]), int(a[i + 5])
        print(live(eid, sport, {"book": bk, "line": line, "under": pr})["text"])
        return
    rows = a[a.index("--rows") + 1]
    tp = a[a.index("--finish-table") + 1] if "--finish-table" in a else DEFAULT_TABLE
    table = load_table(tp)
    sport = "women" if "women" in rows else "men"
    period = 4 if sport == "women" else 2
    for l in open(rows):
        r = json.loads(l)
        if not r.get("row") or not r.get("clock") or r.get("score_total", 0) < 50:
            print("SKIP (hand-added or incomplete)", r.get("game"))
            continue
        try:
            plays = _plays(r["event_id"], sport)
        except Exception as e:
            plays = None
            print("plays unavailable", r["game"], e, file=sys.stderr)
        o = build(r, sport, table, plays=plays, period=period)
        print(o["text"])
        print("   ->", r["game"], "final", r.get("final_total"), r.get("result"))


if __name__ == "__main__":
    main()
