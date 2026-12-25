"""Forward read of the 12-24 pre-registration (`.syndicate/prereg_2026-12-24_suggested_first_3h.md`). Frozen: do not edit after 2026-12-25.

Input: `joined.jsonl` from `build.py` run on data pulled after the read date. Prints, per group, picks, games, the edge at the CLOSING
consensus fair after the frozen shift, its game-clustered 95% interval, the verdict, and realized ROI (secondary, no verdict).
Usage: python forward_read.py <data dir> [--end 2027-01-26]
"""
import collections, json, math, sys

A, B = -0.0319, 0.0418  # frozen shift, `honest_edge.py`
START = "2026-12-25T00:00:00Z"  # first sighting at or after this
EXCHANGES = {"kalshi", "novig", "polymarket", "prophetx"}
MIN_GAMES = {"draftkings": 150, "fanatics": 150, "other books": 150, "nhl props": 150, "exchange": 60, "nfl props": 60}
PASS_EDGE = 1.0


def dec(a):
    return 1 + a / 100 if a > 0 else 1 + 100 / abs(a)


def group(r):
    if r["sport"] in ("nfl", "nhl") and r["family"] == "prop":
        return r["sport"] + " props"
    if r["bk"] in EXCHANGES:
        return "exchange"
    return r["bk"] if r["bk"] in ("draftkings", "fanatics") else "other books"


def cm(rs, key):
    by = collections.defaultdict(list)
    for r in rs:
        by[r["event"]].append(r[key])
    n = sum(map(len, by.values()))
    m = sum(sum(v) for v in by.values()) / n
    G = len(by)
    s = sum((sum(v) - m * len(v)) ** 2 for v in by.values())
    return m, 1.96 * math.sqrt(s) / n * math.sqrt(G / (G - 1)) if G > 1 else float("nan"), n, G


def main():
    S = sys.argv[1]
    end = sys.argv[sys.argv.index("--end") + 1] if "--end" in sys.argv else "9999"
    rows = [json.loads(l) for l in open(S + "/joined.jsonl")]
    rows = [r for r in rows if r["t"] >= START and r["date"] <= end and r["mins"] < 180
            and r.get("pm_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"] <= 120]
    for r in rows:
        r["edge"] = 100 * ((min(0.995, max(0.005, r["pm_close"] + A + B * r["pm_close"]))) * dec(r["px"]) - 1)
        r["roi"] = 100 * r["pnl"]
    for name in sorted({group(r) for r in rows}):
        rs = [r for r in rows if group(r) == name]
        m, hw, n, g = cm(rs, "edge")
        need = MIN_GAMES[name]
        verdict = "UNREADABLE (games < %d)" % need if g < need else ("PASS" if (m >= PASS_EDGE and m - hw > 0) else "NO EDGE SHOWN")
        ro = cm(rs, "roi")
        print(f"{name:12s} picks {n} games {g} | edge at close after shift {m:+.2f} +/- {hw:.2f} | {verdict} | realized {ro[0]:+.2f} +/- {ro[1]:.2f}")


if __name__ == "__main__":
    main()
