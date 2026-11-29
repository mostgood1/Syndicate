#!/bin/bash
# READ-ONLY, nice 19 (lane past-date-chips-latency, todo #871). The comparable-day reading of the past-date
# game-chips fix loaded on web 2026-11-29 19:03:54Z (e0fe19f7f): one CST day's past-date full-board GETs, the
# GAME_CHIPS_PAST_DATE / GAME_CHIPS_INLINE_BUILD lines, recycles and timeouts, then the PRE-REGISTERED verdict.
#   usage: wsl -- bash /mnt/c/tmp/pdcl871/read_sat.sh [CST day, default 2026-12-05] [UTC start inside that day, optional]
# Baseline (11-28, Saturday, before the fix): 3 browser GETs of a past date's full board, 68,715 / 72,490 / 80,041 ms.
# Verdict rule (written 2026-11-29 before the day):
#   MET            browser past-date full-board GETs n >= 1, max <= 15,000 ms, and GAME_CHIPS_PAST_DATE used=True
#                  on >= 90% of that day's past-date lines
#   NOT_MET        browser n >= 1 and (max > 15,000 ms or used share < 90%)
#   NO_POPULATION  browser n = 0 (the all-client numbers are printed, but they do not decide)
renice -n 19 $$ >/dev/null 2>&1
DAY="${1:-2026-12-05}"
L=~/syndicate-prod/logs
T=$(mktemp)
START=$(date -u -d "$DAY 06:00:00 UTC" +%Y-%m-%dT%H:%M:%S)
[ -n "$2" ] && START="${2%Z}"
END=$(date -u -d "$DAY 06:00:00 UTC + 1 day" +%Y-%m-%dT%H:%M:%S)
for f in $L/web.log.1 $L/web.log; do
  [ -f "$f" ] && awk -v s="$START" -v e="$END" 'substr($0,1,19) >= s && substr($0,1,19) < e' "$f"
done > "$T"
python3 - "$T" "$DAY" "$START" "$END" <<'PY'
import collections, json, re, sys
path, day, start, end = sys.argv[1:5]
lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
print(f"=== #871 reading for CST day {day} (UTC {start}..{end}); {len(lines)} web.log lines")
if not lines:
    print("VERDICT: NO_DATA (the window is not in web.log / web.log.1)"); sys.exit(0)
ALL9 = {"mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "soccer"}
TOK_PAST = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z GAME_CHIPS_PAST_DATE ")
TOK_INLINE = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z GAME_CHIPS_INLINE_BUILD ")
rx = re.compile(r'^\S+ .*"GET /api/board/game-chips\?(\S*) HTTP/1\.1" (\d+) \d+ "[^"]*" "([^"]*)" (\d+)ms')
def pct(v, q):
    v = sorted(v); return v[min(len(v) - 1, int(q * (len(v) - 1) + 0.5))] if v else None
past = collections.defaultdict(list); today = collections.defaultdict(list); statuses = collections.Counter()
for l in lines:
    m = rx.match(l)
    if not m:
        continue
    q, status, ua, ms = m.group(1), m.group(2), m.group(3), int(m.group(4))
    params = dict(p.split("=", 1) for p in q.split("&") if "=" in p)
    sports = set(filter(None, params.get("sports", "").split(","))) or ALL9
    if sports != ALL9:
        continue
    who = "browser" if "Mozilla" in ua else ua.split("/")[0][:20]
    d = params.get("date", "")
    (past if d and d < day else today)[who].append(ms)
    if d and d < day:
        statuses[status] += 1
def show(label, groups):
    for who, v in sorted(groups.items()):
        print(f"  {label:8s} {who:16s} n={len(v):4d} p50={pct(v,.5)} p99={pct(v,.99)} max={max(v)} over30s={sum(1 for x in v if x > 30000)}")
print("past-date full-board GETs (ms):"); show("past", past)
print("  statuses:", dict(statuses))
print("same-day full-board GETs (ms, context):"); show("dated", today)
used = collections.Counter(); reasons = collections.Counter(); rebuilt = collections.Counter(); serve = []
for l in lines:
    if not TOK_PAST.match(l):
        continue
    m = dict(kv.split("=", 1) for kv in l.split()[2:] if "=" in kv)
    used[m.get("used")] += 1; reasons[m.get("reason")] += 1
    if m.get("rebuilt") not in (None, "-"):
        rebuilt[m.get("rebuilt")] += 1
    if m.get("serve_ms", "").isdigit():
        serve.append(int(m["serve_ms"]))
n_lines = sum(used.values())
print(f"GAME_CHIPS_PAST_DATE lines={n_lines} used={dict(used)} reasons={dict(reasons)} rebuilt={dict(rebuilt)} "
      f"serve_ms p50={pct(serve,.5)} p99={pct(serve,.99)} max={max(serve) if serve else None}")
inl = []
for l in lines:
    if not TOK_INLINE.match(l):
        continue
    try:
        j = json.loads(l[l.index("{"):])
    except Exception:
        continue
    if j.get("date") and j.get("today") and j["date"] < j["today"]:
        inl.append(j)
if inl:
    w = [j["wall_ms"] for j in inl]
    print(f"past-date inline builds: n={len(inl)} wall p50={pct(w,.5)} p99={pct(w,.99)} max={max(w)} "
          f"sports={dict(collections.Counter(j['sports'] for j in inl))} wait_share={round(sum(j['wait_ms'] for j in inl)/max(1,sum(w)),2)}")
else:
    print("past-date inline builds: n=0")
print("WEB_WORKER_MEMORY_RECYCLE:", sum(1 for l in lines if "WEB_WORKER_MEMORY_RECYCLE {" in l),
      " WORKER TIMEOUT:", sum(1 for l in lines if "WORKER TIMEOUT" in l),
      " Traceback:", sum(1 for l in lines if l.startswith("Traceback") or "Traceback (most recent" in l))
print("baseline 11-28 browser past-date full-board: n=3, 68715 / 72490 / 80041 ms (max 80041)")
b = past.get("browser", [])
share = (used.get("True", 0) / n_lines) if n_lines else 0.0
if not b:
    verdict = "NO_POPULATION"
elif max(b) <= 15000 and share >= 0.90:
    verdict = "MET"
else:
    verdict = "NOT_MET"
print(f"VERDICT: {verdict} (browser n={len(b)} max={max(b) if b else None} ms; used share {share:.2f} of {n_lines})")
PY
rm -f "$T"
