"""Nightly grade, dry-run driver (proposal 2027-01-02; nothing scheduled). No AI credits: reads saved files only.
usage: nightly_grade.py DATE WORKDIR OUT_JSON
Grades ONE date (UTC kickoff date) for every sport that already has frozen, stamped pregame numbers, runs the guard, and writes a small record.
Today: soccer (frozen pre-kickoff builds). Other sports plug in by the same pattern: adapter -> frames -> guard -> grade.
WORKDIR holds pk2.json (frozen builds), fin.json (ESPN finals), map.json (odds event ids) and q_soccer/*.jsonl.gz (quotes)."""
import sys, os, json, subprocess, re, datetime as dt
DATE, W, OUT = sys.argv[1:4]
here = os.path.dirname(os.path.abspath(__file__))
res = dict(date=DATE, generated=dt.datetime.now(dt.timezone.utc).isoformat(), sports={})
env = dict(os.environ, FIRST_DATE=DATE)
txt = os.path.join(W, f"nightly_soccer_{DATE}.txt")
r = subprocess.run([sys.executable, os.path.join(here, "pregame_gap_soccer.py"), os.path.join(W, "pk2.json"), os.path.join(W, "fin.json"), os.path.join(W, "q_soccer/*.jsonl.gz"), txt, os.path.join(W, "map.json"), DATE], capture_output=True, text=True, env=env)
out = open(txt).read() if os.path.exists(txt) else r.stdout + r.stderr
m = re.search(r"graded (\d+) games", out); g = re.search(r"Guard: dropped (\d+), flags (\[.*?\])", out); b = re.search(r"pub: (\d+) games\s+ours ([\d.]+)\s+price ([\d.]+)", out)
res["sports"]["soccer"] = dict(games=int(m.group(1)) if m else 0, guard_dropped=int(g.group(1)) if g else None, guard_flags=g.group(2) if g else None,
                               brier_ours=float(b.group(2)) if b else None, brier_price=float(b.group(3)) if b else None, note="one night is noise: read the running record, not this line")
json.dump(res, open(OUT, "w"), indent=1); print(json.dumps(res, indent=1))
