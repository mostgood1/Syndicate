"""Turn college pregame_sim files into the cheat-sheet-like JSON the basketball adapter reads, stamped per game with computed_at.
usage: pregame_sim_to_cs.py SIMDIR QUOTE_GLOB OUT_PREFIX VARIANT...   (VARIANT in mean | calibrated | raw)
Odds event ids come from the recorder quote files (home/away names + commence time). Writes OUT_PREFIX_<variant>.json.
mean = mean of the simulated margin/total (what the sheet shows as projected); calibrated = provenance pregameHomeMargin/pregameTotal; raw = rawPregameHomeMargin/rawPregameTotal."""
import sys, os, re, json, gzip, glob, datetime as dt
SIMDIR, QG, OUTP = sys.argv[1:4]; VARIANTS = sys.argv[4:] or ["mean", "calibrated", "raw"]
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T")).timestamp()
_S = {"grand canyon antelopes": "grand canyon lopes"}
def norm(n):
    n = (n or "").lower().strip(); n = re.sub(r"\bcsu\b", "cal state", n); n = re.sub(r"\but-", "ut ", n); n = re.sub(r"\bst\b(?!\.)", "state", n); return _S.get(n, n)
ev = {}
for f in sorted(glob.glob(QG)):
    for l in gzip.open(f, "rt"):
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("kind") != "game" or not r.get("event_id"): continue
        ev[r["event_id"]] = (norm(r["home_team"]), norm(r["away_team"]), ep(r["commence_time"]), r["home_team"], r["away_team"])
idx = {}
for e, (h, a, t, hn, an) in ev.items(): idx.setdefault((h, a), []).append((t, e, hn, an))
outs = {v: {} for v in VARIANTS}; n = m = 0
for p in sorted(glob.glob(os.path.join(SIMDIR, "20*.json"))):
    try: d = json.load(open(p))
    except ValueError: continue
    for gid, g in d.get("games", {}).items():
        n += 1
        st = g.get("start_time_utc"); h = norm(g["home"]["name"]); a = norm(g["away"]["name"])
        if not st: continue
        t = ep(st); c = [x for x in idx.get((h, a), []) if abs(x[0] - t) < 6 * 3600]
        if not c: continue
        m += 1; t0, e, hn, an = c[0]; pv = g.get("provenance") or {}
        vals = {"mean": (g.get("home_margin_mean"), g.get("total_mean")), "calibrated": (pv.get("pregameHomeMargin"), pv.get("pregameTotal")), "raw": (pv.get("rawPregameHomeMargin"), pv.get("rawPregameTotal"))}
        iso = dt.datetime.fromtimestamp(t0, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for v in VARIANTS:
            mm, tm = vals[v]
            if mm is None and tm is None: continue
            rows = []
            if mm is not None: rows.append(dict(ev=e, market="spreads", side="home", side_name=hn, line=None, proj=mm, proj_side=hn, commence=iso, home=hn, away=an))
            if tm is not None: rows.append(dict(ev=e, market="totals", side="over", side_name="over", line=None, proj=tm, proj_side="over", commence=iso, home=hn, away=an))
            outs[v][f"{os.path.basename(p)[12:22]}#{gid}"] = dict(generated_at=g["computed_at"], rows=rows, n_games=1)
for v in VARIANTS:
    json.dump(outs[v], open(f"{OUTP}_{v}.json", "w")); print(v, len(outs[v]))
print("sim games", n, "matched to a quoted event", m)
