"""Rail Watch tick: one Claude-free reading of the Layer 2 Games Rail, rendered as a self-contained HTML page.

Run by the Windows task "SyndicateRailWatch" every ~20 min (pythonw, no window). Read-only on the fleet: the probe
reads the served APIs, the WSL helpers read logs and Redis at nice 19. Writes:
  C:\\SyndicateProd\\railmon\\dash\\rows_<D>.jsonl          one row per reading (dash_update.py, the same rows the monitor uses)
  C:\\SyndicateProd\\railmon\\railwatch\\extra_<D>.jsonl    memory-guard counts, parent RSS, games with no live model
  C:\\SyndicateProd\\railmon\\railwatch\\index.html         the page (also copied to ~/syndicate-prod/data/reports/rail_watch/)
  C:\\SyndicateProd\\railmon\\railwatch\\tick.log           one line per tick
Quiet hours 2:00-10:00 AM CST are skipped unless --force. The slate day D rolls at 5 AM CST.

  pythonw C:\\SyndicateProd\\railmon\\railwatch\\tick.py [--force] [--render-only]
"""
import datetime as dt
import glob
import html
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
UTC = dt.timezone.utc
R = r"C:\SyndicateProd\railmon"
OUT = os.path.join(R, "railwatch")
DASH = os.path.join(R, "dash")
READINGS = os.path.join(R, "readings")
REPOS = [r"C:\Users\tempadmin\Coding\Syndicate", r"C:\Users\tempadmin\Coding\Syndicate\.claude\worktrees\brave-swanson-6e6c6a"]
PY = sys.executable  # pythonw under the task; its children get no console either
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FLEET_PAGE = "~/syndicate-prod/data/reports/rail_watch/index.html"
os.makedirs(OUT, exist_ok=True)


def log(msg):
    with open(os.path.join(OUT, "tick.log"), "a", encoding="utf-8") as f:
        f.write(dt.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + msg + "\n")


def run(cmd, timeout, cwd=None, stdout_path=None):
    t0 = time.time()
    try:
        if stdout_path:
            with open(stdout_path, "w", encoding="utf-8") as so, open(stdout_path + ".err", "w", encoding="utf-8") as se:
                p = subprocess.run(cmd, cwd=cwd, stdout=so, stderr=se, stdin=subprocess.DEVNULL, timeout=timeout,
                                   creationflags=NOWIN)
            try:
                err = open(stdout_path + ".err", encoding="utf-8", errors="replace").read()
            except OSError:
                err = ""
            return p.returncode, "", err[-400:], time.time() - t0
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout, creationflags=NOWIN, text=True,
                           errors="replace")
        return p.returncode, p.stdout, p.stderr[-400:], time.time() - t0
    except subprocess.TimeoutExpired:
        return -9, "", "timeout", time.time() - t0


def wsl(cmd, timeout):
    return run(["wsl", "--", "bash", "-c", cmd], timeout)


def slate_day(now_ct):
    return (now_ct - dt.timedelta(hours=5)).date().isoformat()


def rows_path(day):
    return os.path.join(DASH, "rows.jsonl" if day == "2026-11-18" else f"rows_{day}.jsonl")


def read_jsonl(path):
    out = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def tick(day, now_utc):
    rows = read_jsonl(rows_path(day))
    n = max([r.get("n", 0) for r in rows] or [0]) + 1
    if rows:
        prev = max(r["at"] for r in rows)
    else:
        prev = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(10, 0), CT).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    dd = day[5:7] + day[8:10]
    probe_out = os.path.join(OUT, f"auto_{dd}r{n}_probe.txt")
    metrics_out = os.path.join(DASH, f"m_auto_{dd}_{n}.json")
    repo = next((p for p in REPOS if os.path.exists(os.path.join(p, "scripts", "layer2_rail_monitor_probe.py"))), None)
    if not repo:
        log("no repo with the probe; skipped")
        return
    before = set(glob.glob(os.path.join(READINGS, "20*")))
    rc, _, err, secs = run([PY, "scripts/layer2_rail_monitor_probe.py", "--no-page", "--log-minutes", "25", "--out-dir", READINGS], 300,
                           cwd=repo, stdout_path=probe_out)
    if rc != 0:
        log(f"probe rc={rc} {secs:.0f}s {err.strip()[:200]}")
        return
    new = sorted(set(glob.glob(os.path.join(READINGS, "20*"))) - before)
    if not new:
        log("probe wrote no readings dir")
        return
    rdir = new[-1]
    rc, _, err, _ = run(["wsl", "--", "nice", "-n", "19", "python3", "/mnt/c/SyndicateProd/railmon/dash/d4metrics.py", prev, day],
                        300, stdout_path=metrics_out)
    if rc != 0:
        log(f"d4metrics rc={rc} {err.strip()[:200]}")
        return
    since_ct = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(5, 0), CT).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")
    rc7, p7, _, _ = wsl(f"cd ~/syndicate-prod && nice -n 19 python3 /mnt/c/SyndicateProd/railmon/p7count.py {since_ct}", 240)
    p29_cmd = "cd ~/syndicate-prod && nice -n 19 ~/.venvs/syndicate/bin/python /mnt/c/SyndicateProd/railmon/p29_orient.py"
    rc29, p29, err29, s29 = wsl(p29_cmd, 120)
    # 11-22 R21 (the fleet-watcher's flag): p29 failed for the whole tick, so every no-model game read "unknown", and
    # this line threw away its rc and stderr, so the cause was never recorded. Its live-rail GET never reached web.log,
    # and a by-hand rerun 16 min later took 0.35 s with rc 0. Log the failure, then retry once: the retry is one 60 ms
    # live-rail GET plus snapshot reads, all read-only.
    if rc29 != 0 or not p29.strip():
        log(f"p29 rc={rc29} {s29:.0f}s {err29.strip()[-200:]!r}; retrying once")
        rc29, p29, err29, s29 = wsl(p29_cmd, 120)
        if rc29 != 0 or not p29.strip():
            log(f"p29 retry rc={rc29} {s29:.0f}s {err29.strip()[-200:]!r}")
    rcps, ps, _, _ = wsl("ps -eo pid,rss,etimes,args | grep -E 'run_refresh_worker.py|board_build_process --serve' | grep -v grep", 30)
    # 11-25 (R-B, #844 CHANGE D loaded 11-24): the lean tick never ran the #844 grid sampler, so the 11-24 evening has
    # no P2/P3 samples. Sample the 11-25 and 11-26 slates at every tick (read-only: one grid JSON read per sport,
    # appends to C:\SyndicateProd\railmon\p844_<day>.jsonl). Its result does not gate the tick.
    if day <= "2026-11-26":
        rc844, _, err844, _ = wsl(f"nice -n 19 bash /mnt/c/SyndicateProd/railmon/p844.sh {day} > /dev/null", 120)
        if rc844 != 0:
            log(f"p844 rc={rc844} {err844.strip()[-200:]!r}")
    note = "auto"
    # 11-21: hand p29's per-game lines to dash_update so the row says WHY each no-model game has none
    orient_args = []
    if rc29 == 0 and p29.strip():
        orient_out = os.path.join(DASH, f"orient_auto_{dd}_{n}.txt")
        with open(orient_out, "w", encoding="utf-8") as f:
            f.write(p29)
        orient_args = ["--orient", orient_out]
    rc, out, err, _ = run([PY, os.path.join(DASH, "dash_update.py"), "row", "--n", str(n), "--day", day, "--probe", probe_out,
                           "--metrics", metrics_out, "--dir", rdir, "--note", note] + orient_args, 120)
    if rc != 0:
        log(f"dash_update rc={rc} {err.strip()[:200]}")
        return
    run([PY, os.path.join(DASH, "dash_update.py"), "build", "--day", day], 60)
    extra = {"n": n, "at": os.path.basename(rdir), "p7": p7.strip().splitlines()[1:] if rc7 == 0 else None,
             "ps": [l.split()[:3] + [("board child" if "board_build" in l else "parent")] for l in ps.splitlines()] if rcps == 0 else [],
             "orient": [json.loads(l) for l in p29.splitlines() if l.startswith("{")] if rc29 == 0 else []}
    with open(os.path.join(OUT, f"extra_{day}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(extra) + "\n")
    log(f"reading {day} n={n} ok ({os.path.basename(rdir)})")


def prune():
    """The probe saves a ~23 MB query.json per reading that nothing downstream reads. Drop it after 6 h; drop whole
    reading dirs after 10 days (the grader reads rail.json / reading.json for the slate day only)."""
    cut_q = time.time() - 6 * 3600
    cut_d = time.time() - 10 * 86400
    for d in glob.glob(os.path.join(READINGS, "20*")):
        try:
            m = os.path.getmtime(d)
            if m < cut_d:
                shutil.rmtree(d, ignore_errors=True)
                continue
            q = os.path.join(d, "query.json")
            if os.path.exists(q) and os.path.getmtime(q) < cut_q:
                os.remove(q)
        except OSError:
            pass


# ---------------------------------------------------------------- page

def fmt_ct(z):
    try:
        t = dt.datetime.strptime(z, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).astimezone(CT)
    except (TypeError, ValueError):
        return "?"
    return t.strftime("%#I:%M %p") if os.name == "nt" else t.strftime("%-I:%M %p")


def num(v, nd=0, suf=""):
    if v is None:
        return "–"
    try:
        return f"{float(v):,.{nd}f}{suf}"
    except (TypeError, ValueError):
        return html.escape(str(v))


def chart(rows):
    rows = [r for r in rows if r.get("at")]
    if len(rows) < 2:
        return '<p class="note">The chart starts after the second reading.</p>'
    W, H, L, B, T = 900, 260, 40, 30, 14
    xs = [L + i * (W - L - 12) / (len(rows) - 1) for i in range(len(rows))]
    series = [("live games", "live_games", "var(--s1)"), ("flags shown", "flags_shown", "var(--s2)"),
              ("games with no live model", "live_games_no_model", "var(--bad)")]
    top = max([max(r.get(k) or 0 for r in rows) for _, k, _ in series] + [5])
    top = int((top + 4) // 5 * 5)
    y = lambda v: H - B - (v or 0) * (H - B - T) / top
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Live games, flags and games with no live model per reading">']
    for g in range(0, top + 1, max(1, top // 5)):
        parts.append(f'<line x1="{L}" x2="{W - 12}" y1="{y(g):.1f}" y2="{y(g):.1f}" class="grid"/>'
                     f'<text x="{L - 6}" y="{y(g) + 4:.1f}" class="ax" text-anchor="end">{g}</text>')
    for label, k, c in series:
        pts = " ".join(f"{x:.1f},{y(r.get(k)):.1f}" for x, r in zip(xs, rows))
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="2.5" stroke-linejoin="round"/>')
    step = max(1, len(rows) // 8)
    for i in range(0, len(rows), step):
        parts.append(f'<text x="{xs[i]:.1f}" y="{H - 8}" class="ax" text-anchor="middle">{html.escape(fmt_ct(rows[i]["at"]))}</text>')
    parts.append("</svg>")
    legend = "".join(f'<span><i style="background:{c}"></i>{label}</span>' for label, _, c in series)
    return f'<div class="legend">{legend}</div>' + "".join(parts)


def render(day):
    rows = sorted(read_jsonl(rows_path(day)), key=lambda r: r["at"])
    extra = read_jsonl(os.path.join(OUT, f"extra_{day}.jsonl"))
    last_x = extra[-1] if extra else {}
    last = rows[-1] if rows else {}
    try:
        results = json.load(open(os.path.join(DASH, "rail_results.json"), encoding="utf-8"))
    except (OSError, ValueError):
        results = []
    tot = lambda k: sum(int(r.get(k) or 0) for r in rows)
    eve = [r for r in rows if "23:30" <= r["at"][11:16] or r["at"][11:16] <= "04:30"]
    eve_gap = max([r.get("board_pub_gap_max_s") or 0 for r in eve] or [0])
    tiles = [
        ("Live games now", num(last.get("live_games")), ""),
        ("Flags shown now", num(last.get("flags_shown")), ""),
        ("False / missed today", f"{tot('flags_false')} / {tot('flags_missed')}", "good" if tot("flags_false") + tot("flags_missed") == 0 else "bad"),
        ("Games with no live model now", num(last.get("live_games_no_model")), "warn" if (last.get("live_games_no_model") or 0) else "good"),
        ("Score-floor violations today", str(tot("floor_violations")), "good" if tot("floor_violations") == 0 else "bad"),
        ("Card contradictions today", str(tot("ours_contradictions")), "good" if tot("ours_contradictions") == 0 else "bad"),
        ("Longest board gap, evening", num(eve_gap, 0, " s") if eve else "–", "good" if eve and eve_gap <= 1800 else ("bad" if eve else "")),
        ("Board query now", num(last.get("query_s"), 1, " s"), "warn" if (last.get("query_s") or 0) > 8 else ""),
    ]
    tile_html = "".join(f'<div class="tile {c}"><div class="v">{v}</div><div class="k">{html.escape(k)}</div></div>' for k, v, c in tiles)
    # priced rows only from 11-21 (the same rule as the row's live_games_no_model); older lines count every row
    dark = [o for o in (last_x.get("orient") or []) if o.get("matchup")
            and ((o.get("priced") and not o.get("priced_with_model")) if "priced" in o else not o.get("with_model"))]
    dark_html = "".join(f"<li>{html.escape(o['sport'].upper())} {html.escape(o['matchup'])}: {o.get('rows')} rows, "
                        f"{'teams REVERSED vs the re-sim (I-29)' if o.get('resim') == 'REVERSED' else ('not matched in the re-sim snapshot' if o.get('resim') == 'not_in_resim' else html.escape('the live snapshot is stale, so a game that started since is absent: ' + str(o.get('detail') or '')) if o.get('resim') == 'snapshot_stale' else 're-simmed, but no row carries its model (join defect?)' if o.get('reason') == 'resimmed' else html.escape('re-sim refused it: ' + str(o.get('reason') or 'reason not recorded') + (' (' + str(o['detail']) + ')' if o.get('detail') else '')))}</li>"
                        for o in dark) or "<li>None at the latest reading.</li>"
    mem = "<br>".join(html.escape(l) for l in (last_x.get("p7") or [])) or "–"
    ps_html = ", ".join(f"{html.escape(p[3])} {int(p[1]) / 1024 / 1024:.2f} GB" for p in (last_x.get("ps") or []) if len(p) >= 4 and p[1].isdigit()) or "–"
    trs = []
    for r in reversed(rows[-40:]):
        trs.append("<tr>" + "".join(f"<td>{c}</td>" for c in [
            html.escape(fmt_ct(r["at"])), num(r.get("live_games")), num(r.get("flags_shown")),
            f"{num(r.get('flags_false'))} / {num(r.get('flags_missed'))}", num(r.get("dark_rows")), num(r.get("live_games_no_model")),
            num(r.get("floor_violations")), f"{num(r.get('board_pub_gap_median_s'))} / {num(r.get('board_pub_gap_max_s'))}",
            num(r.get("query_s"), 1), num(r.get("live_rows")), num(r.get("host_load"), 1)]) + "</tr>")
    res = [x for x in results if x.get("kind") == "all"]
    res_rows = "".join(
        f"<tr><td>{html.escape(x['day'])}</td><td>{num(x.get('flags'))}</td><td>{num(x.get('won'))}-{num(x.get('lost'))}</td>"
        f"<td>{num(x.get('hit_pct'), 1, '%')}</td><td>{num(x.get('fair_pct'), 1, '%')}</td><td>{num(x.get('edge_pp'), 1)}</td>"
        f"<td>{'[' + num(x.get('ci90_lo_pp'), 1) + ', ' + num(x.get('ci90_hi_pp'), 1) + ']' if x.get('ci90_lo_pp') is not None else '–'}</td></tr>"
        for x in sorted(res, key=lambda x: x["day"], reverse=True))
    updated = dt.datetime.now(CT).strftime("%a %b %d, %#I:%M %p CST" if os.name == "nt" else "%a %b %d, %-I:%M %p CST")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="300"><title>Rail Watch</title>
<style>
:root {{ --bg:#f7f6f2; --card:#fff; --ink:#1d1c1a; --mute:#6b6862; --line:#e4e1da; --s1:#2f6fd0; --s2:#c77d10; --bad:#c2402a; --good:#2f8a4f; --warn:#b7791f; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#141413; --card:#1e1d1b; --ink:#ecebe7; --mute:#a19e97; --line:#33312d; --s1:#6aa1f0; --s2:#e3a447; --bad:#e86f5a; --good:#5cc27f; --warn:#e0a84a; }} }}
* {{ box-sizing:border-box; }} body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif; }}
.wrap {{ max-width:1100px; margin:0 auto; padding:20px 16px 40px; }} h1 {{ font-size:26px; margin:0 0 4px; }} h2 {{ font-size:17px; margin:26px 0 10px; }}
.sub {{ color:var(--mute); font-size:13px; }} .tiles {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(170px,1fr)); gap:10px; margin-top:16px; }}
.tile {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px; }} .tile .v {{ font-size:24px; font-weight:700; font-variant-numeric:tabular-nums; }}
.tile .k {{ color:var(--mute); font-size:12px; margin-top:2px; }} .tile.good .v {{ color:var(--good); }} .tile.bad .v {{ color:var(--bad); }} .tile.warn .v {{ color:var(--warn); }}
.card {{ background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px; overflow-x:auto; }}
svg {{ width:100%; height:auto; display:block; }} .grid {{ stroke:var(--line); }} .ax {{ fill:var(--mute); font-size:11px; }}
.legend {{ display:flex; gap:16px; flex-wrap:wrap; font-size:12px; color:var(--mute); margin-bottom:6px; }} .legend i {{ display:inline-block; width:12px; height:3px; margin-right:6px; vertical-align:middle; }}
table {{ border-collapse:collapse; width:100%; font-size:13px; font-variant-numeric:tabular-nums; }} th,td {{ text-align:right; padding:5px 8px; border-bottom:1px solid var(--line); white-space:nowrap; }}
th:first-child,td:first-child {{ text-align:left; }} th {{ color:var(--mute); font-weight:600; }} ul {{ margin:6px 0; padding-left:20px; }} .note {{ color:var(--mute); font-size:13px; }}
</style></head><body><div class="wrap">
<h1>Rail Watch</h1><div class="sub">Layer 2 Games Rail on the fleet · slate {html.escape(day)} · updated {html.escape(updated)} · {len(rows)} readings today · refreshes itself every ~20 min, no Claude involved</div>
<div class="tiles">{tile_html}</div>
<h2>Through the day</h2><div class="card">{chart(rows)}</div>
<h2>Live games with no live model (latest reading)</h2><div class="card"><ul>{dark_html}</ul>
<p class="note">NHL coverage flicker (I-30) and NFL totals (no distribution) also leave games unpriced; the readings table counts every sport.</p></div>
<h2>Board memory guard today (#850)</h2><div class="card"><div class="note">{mem}</div><p class="note">Processes: {ps_html}</p></div>
<h2>Readings</h2><div class="card"><table><thead><tr><th>Time</th><th>Live</th><th>Flags</th><th>False / missed</th><th>Dark rows</th><th>No-model games</th><th>Floor viol.</th><th>Board gap med / max s</th><th>Query s</th><th>Rail rows</th><th>Host load</th></tr></thead><tbody>{''.join(trs)}</tbody></table></div>
<h2>Flag results by day (graded on finals each night)</h2><div class="card"><table><thead><tr><th>Day</th><th>Flags</th><th>W-L</th><th>Hit</th><th>Fair</th><th>Edge pp</th><th>90% CI pp</th></tr></thead><tbody>{res_rows}</tbody></table></div>
<p class="note">Read-only probe of the served APIs plus fleet logs. Built by C:\\SyndicateProd\\railmon\\railwatch\\tick.py (backup: scripts/rail_monitor/railwatch_tick.py). The nightly grade comes from the Claude close.</p>
</div></body></html>"""


DAY_PAGES = {  # the Claude-written day pages (private claude.ai links)
    "2026-11-15": "https://claude.ai/artifact/BJwFByJoeonxBCHPeRTnP7",
    "2026-11-16": "https://claude.ai/artifact/NatuXkAdpFRR3RN5EmBjRq",
    "2026-11-17": "https://claude.ai/artifact/HBPdAGfJxCjGcAF76iNx2f",
    "2026-11-18": "https://claude.ai/artifact/ESGaWMYhR7JH6EWfeqiViY",
    "2026-11-19": "https://claude.ai/artifact/XxP9SEsLj9NFebk8G1YEs3",
}


def all_days(today):
    days = {today}
    for p in glob.glob(os.path.join(DASH, "rows_20*.jsonl")):
        days.add(os.path.basename(p)[5:15])
    if os.path.exists(os.path.join(DASH, "rows.jsonl")):
        days.add("2026-11-18")
    return sorted(d for d in days if d <= today)


def day_label(day):
    d = dt.date.fromisoformat(day)
    return d.strftime("%a %b ") + str(d.day)


def readings_table(rows, limit=60):
    trs = []
    for r in reversed(rows[-limit:]):
        trs.append("<tr>" + "".join(f"<td>{c}</td>" for c in [
            html.escape(fmt_ct(r["at"])), num(r.get("live_games")), num(r.get("flags_shown")),
            f"{num(r.get('flags_false'))} / {num(r.get('flags_missed'))}", num(r.get("dark_rows")), num(r.get("live_games_no_model")),
            num(r.get("floor_violations")), f"{num(r.get('board_pub_gap_median_s'))} / {num(r.get('board_pub_gap_max_s'))}",
            num(r.get("query_s"), 1), num(r.get("live_rows")), num(r.get("host_load"), 1)]) + "</tr>")
    return ('<table><thead><tr><th>Time (CST)</th><th>Live</th><th>Flags</th><th>False / missed</th><th>Dark rows</th>'
            '<th>No-model games</th><th>Floor viol.</th><th>Board gap med / max s</th><th>Query s</th><th>Rail rows</th>'
            f'<th>Host load</th></tr></thead><tbody>{"".join(trs)}</tbody></table>')


def day_stats(day, rows, results):
    g = lambda k: [r.get(k) for r in rows if r.get(k) is not None]
    eve = [r.get("board_pub_gap_max_s") for r in rows if r.get("board_pub_gap_max_s") is not None
           and ("23:30" <= r["at"][11:16] or r["at"][11:16] <= "04:30")]
    q = sorted(g("query_s"))
    res = next((x for x in results if x.get("day") == day and x.get("kind") == "all"), None)
    return {"day": day, "n": len(rows), "live": max(g("live_games") or [0]), "flags": max(g("flags_shown") or [0]),
            "false": sum(g("flags_false")), "missed": sum(g("flags_missed")),
            "nomodel": max(g("live_games_no_model")) if g("live_games_no_model") else None,
            "floor": sum(g("floor_violations")) if g("floor_violations") else None,
            "gap": max(eve) if eve else None, "q50": q[len(q) // 2] if q else None, "res": res}


def trend_chart(stats):
    pts = [s for s in stats if s["res"] and s["res"].get("hit_pct") is not None]
    if len(pts) < 2:
        return ""
    W, H, L, B, T = 900, 220, 44, 30, 14
    xs = [L + i * (W - L - 20) / (len(pts) - 1) for i in range(len(pts))]
    lo = int(min(min(s["res"]["hit_pct"], s["res"]["fair_pct"]) for s in pts) // 5 * 5) - 5
    hi = int(max(max(s["res"]["hit_pct"], s["res"]["fair_pct"]) for s in pts) // 5 * 5) + 10
    y = lambda v: H - B - (v - lo) * (H - B - T) / (hi - lo)
    parts = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Graded flag hit rate against book fair, by day">']
    for gv in range(lo, hi + 1, 5):
        parts.append(f'<line x1="{L}" x2="{W - 20}" y1="{y(gv):.1f}" y2="{y(gv):.1f}" class="grid"/><text x="{L - 6}" y="{y(gv) + 4:.1f}" class="ax" text-anchor="end">{gv}%</text>')
    for key, color in (("hit_pct", "var(--s1)"), ("fair_pct", "var(--mute)")):
        parts.append('<polyline points="' + " ".join(f"{x:.1f},{y(s['res'][key]):.1f}" for x, s in zip(xs, pts))
                     + f'" fill="none" stroke="{color}" stroke-width="2.5"/>')
        parts.extend(f'<circle cx="{x:.1f}" cy="{y(s["res"][key]):.1f}" r="3.5" fill="{color}"/>' for x, s in zip(xs, pts))
    parts.extend(f'<text x="{x:.1f}" y="{H - 8}" class="ax" text-anchor="middle">{html.escape(s["day"][5:])}</text>' for x, s in zip(xs, pts))
    parts.append("</svg>")
    return ('<div class="legend"><span><i style="background:var(--s1)"></i>flags won, %</span>'
            '<span><i style="background:var(--mute)"></i>book fair (break-even), %</span></div>' + "".join(parts))


def render_multi(today):
    try:
        results = json.load(open(os.path.join(DASH, "rail_results.json"), encoding="utf-8"))
    except (OSError, ValueError):
        results = []
    days = all_days(today)
    rows_by = {d: sorted(read_jsonl(rows_path(d)), key=lambda r: r["at"]) for d in days}
    # Today keeps the full single-day page (tiles, chart, games with no model, memory guard, readings, results).
    today_html = render(today)
    body = today_html[today_html.index('<div class="wrap">') + len('<div class="wrap">'):today_html.rindex("</div></body>")]
    head = today_html[:today_html.index("<body>")]
    stats = [day_stats(d, rows_by[d], results) for d in days]
    trs = []
    for s in reversed(stats):
        r = s["res"] or {}
        page = DAY_PAGES.get(s["day"])
        trs.append("<tr>" + "".join(f"<td>{c}</td>" for c in [
            f'<a href="#day-{s["day"]}" data-day="{s["day"]}">{html.escape(day_label(s["day"]))}</a>', num(s["n"]), num(s["live"]), num(s["flags"]),
            f"{s['false']} / {s['missed']}", num(s["nomodel"]), num(s["floor"]), num(s["gap"], 0, " s"), num(s["q50"], 1, " s"),
            (f"{num(r.get('won'))}-{num(r.get('lost'))}" if r else "–"),
            (f"{num(r.get('hit_pct'), 1, '%')} vs {num(r.get('fair_pct'), 1, '%')}" if r else "–"),
            ("[" + num(r.get("ci90_lo_pp"), 1) + ", " + num(r.get("ci90_hi_pp"), 1) + "]" if r and r.get("ci90_lo_pp") is not None else "–"),
            (f'<a href="{page}" target="_blank" rel="noopener">page</a>' if page else "–")]) + "</tr>")
    alldays = (f'<section class="day" id="day-all" data-day="all"><h2>All days, {html.escape(days[0])} to {html.escape(days[-1])}</h2>'
               f'<div class="card">{trend_chart(stats)}</div>'
               '<div class="card" style="margin-top:12px"><table><thead><tr><th>Day</th><th>Readings</th><th>Peak live</th>'
               '<th>Peak flags</th><th>False / missed</th><th>Peak no-model</th><th>Floor viol.</th><th>Board gap, evening max</th>'
               '<th>Query p50</th><th>Graded W-L</th><th>Hit vs fair</th><th>90% CI pp</th><th>Day page</th></tr></thead>'
               f'<tbody>{"".join(trs)}</tbody></table>'
               '<p class="note">Graded columns come from the nightly close (finals by date, first sighting of each flag). 11-15..11-17 rows were '
               'rebuilt from the saved readings, without the fleet-log columns (board gaps, sweeps), which had rotated. Day pages are the private '
               'claude.ai write-ups.</p></div></section>')
    past = []
    for d in reversed(days):
        if d == today:
            continue
        rows = rows_by[d]
        st = next(s for s in stats if s["day"] == d)
        r = st["res"] or {}
        summary = (f"{st['n']} readings · peak {st['live']} live games and {st['flags']} flags · false / missed {st['false']} / {st['missed']}"
                   + (f" · graded {num(r.get('won'))}-{num(r.get('lost'))}, hit {num(r.get('hit_pct'), 1, '%')} vs fair {num(r.get('fair_pct'), 1, '%')}" if r else ""))
        page = DAY_PAGES.get(d)
        past.append(f'<section class="day" id="day-{d}" data-day="{d}" hidden><h2>{html.escape(day_label(d))}</h2>'
                    f'<p class="sub">{html.escape(summary)}' + (f' · <a href="{page}" target="_blank" rel="noopener">day page</a>' if page else "")
                    + f'</p><div class="card">{chart(rows)}</div><h2>Readings</h2><div class="card">{readings_table(rows)}</div></section>')
    nav = ('<nav class="days"><a href="#day-today" data-day="today" class="on">Today</a>'
           + "".join(f'<a href="#day-{d}" data-day="{d}">{html.escape(d[5:])}</a>' for d in reversed(days) if d != today)
           + '<a href="#day-all" data-day="all">All days</a></nav>')
    css = ('<style>.days{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0 4px}.days a{padding:5px 11px;border:1px solid var(--line);'
           'border-radius:999px;color:var(--ink);text-decoration:none;font-size:13px;background:var(--card)}.days a.on{background:var(--ink);color:var(--bg)}'
           'a{color:var(--s1)}</style>')
    js = ("<script>(function(){function show(k){document.querySelectorAll('section.day').forEach(function(s){s.hidden=(s.dataset.day!==k)});"
          "document.querySelectorAll('nav.days a').forEach(function(a){a.classList.toggle('on',a.dataset.day===k)})}"
          "function fromHash(){var h=(location.hash||'').replace('#day-','');show(h&&document.querySelector('section.day[data-day=\"'+h+'\"]')?h:'today')}"
          "document.addEventListener('click',function(e){var a=e.target.closest('a[data-day]');if(!a)return;e.preventDefault();"
          "history.replaceState(null,'','#day-'+a.dataset.day);show(a.dataset.day);window.scrollTo(0,0)});"
          "window.addEventListener('hashchange',fromHash);fromHash()})();</script>")
    return (head.replace("</head>", css + "</head>") + '<body><div class="wrap">' + nav
            + f'<section class="day" id="day-today" data-day="today">{body}</section>' + "".join(past) + alldays
            + "</div>" + js + "</body></html>")


PRIMARY = r"C:\Users\tempadmin\Coding\Syndicate"


def stale(path, hours):
    try:
        return time.time() - os.path.getmtime(path) > hours * 3600
    except OSError:
        return True


def refresh_findings(days):
    """Each day's monitor write-up, for display: `git show origin/main:<findings file>` from the primary tree (read-only:
    a fetch plus object reads; the working tree is never touched). At most hourly; the last copy is kept on failure."""
    marker = os.path.join(OUT, "findings_fetched.txt")
    if not stale(marker, 1):
        return
    run(["git", "-C", PRIMARY, "fetch", "-q", "origin"], 120)
    got = 0
    for d in days:
        try:  # bytes, decoded as UTF-8 (text mode would use the Windows code page and garble dashes)
            p = subprocess.run(["git", "-C", PRIMARY, "show", f"origin/main:.syndicate/findings_{d}_layer2_rail_monitor.md"],
                               capture_output=True, timeout=60, creationflags=NOWIN)
            rc, out = p.returncode, p.stdout.decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            rc, out = -9, ""
        if rc == 0 and out.strip():
            tmp = os.path.join(OUT, f"findings_{d}.md.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(out)
            os.replace(tmp, os.path.join(OUT, f"findings_{d}.md"))
            got += 1
    with open(marker, "w", encoding="utf-8") as f:
        f.write(dt.datetime.now(UTC).isoformat())
    log(f"findings refreshed for {got} of {len(days)} days")


def refresh_product(now_ct):
    """The live dashboard's product datasets, once a day after 10 AM CST: the fleet scorecard / suggested-set / cheat-sheet
    series (read-only WSL scripts), then the local builders. Same steps the Claude morning upkeep used to run."""
    if now_ct.hour < 10 or not stale(os.path.join(DASH, "board_results.json"), 18):
        return
    ok = True
    for script, out_name in (("perf_series.py", "perf_series_raw.json"), ("sug_series.py", "sug_raw.json"), ("cs_series.py", "cs_raw.json")):
        rc, _, err, _ = run(["wsl", "--", "nice", "-n", "19", "python3", f"/mnt/c/SyndicateProd/railmon/dash/{script}"], 600,
                            stdout_path=os.path.join(DASH, out_name + ".tmp"))
        if rc == 0 and os.path.getsize(os.path.join(DASH, out_name + ".tmp")) > 2:
            os.replace(os.path.join(DASH, out_name + ".tmp"), os.path.join(DASH, out_name))
        else:
            ok = False
            log(f"product {script} rc={rc} {err.strip()[:160]}")
    run([PY, os.path.join(DASH, "cs_split.py")], 120, cwd=DASH)
    rc, _, err, _ = run([PY, os.path.join(DASH, "perf_build.py")], 300, cwd=DASH)
    log(f"product refreshed ok={ok} perf_build rc={rc}")


def publish(day):
    sys.path.insert(0, OUT)
    import page as page_mod  # noqa: E402  (C:\SyndicateProd\railmon\railwatch\page.py)
    try:
        refresh_findings(page_mod.all_days(day))
    except Exception:
        log("findings refresh ERROR " + traceback.format_exc().replace("\n", " | ")[-300:])
    try:
        refresh_product(dt.datetime.now(CT))
    except Exception:
        log("product refresh ERROR " + traceback.format_exc().replace("\n", " | ")[-300:])
    try:  # 12-04: fleet loads straight from the fleet reflog, so a daytime load shows without waiting for the close
        rc, out, err, _ = run([PY, r"C:\SyndicateProd\railwatch\loads_auto.py"], 90, cwd=r"C:\SyndicateProd\railwatch")
        log(f"loads_auto rc={rc} {(out or '').strip()[-160:]}")
    except Exception:
        log("loads_auto ERROR " + traceback.format_exc().replace("\n", " | ")[-300:])
    page = page_mod.render_all(day)
    path = os.path.join(OUT, "index.html")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(page)
    os.replace(path + ".tmp", path)
    wsl(f"mkdir -p ~/syndicate-prod/data/reports/rail_watch && cp /mnt/c/SyndicateProd/railmon/railwatch/index.html {FLEET_PAGE}.tmp && mv -f {FLEET_PAGE}.tmp {FLEET_PAGE}", 60)


def main():
    force = "--force" in sys.argv
    now_utc = dt.datetime.now(UTC)
    now_ct = now_utc.astimezone(CT)
    day = slate_day(now_ct)
    try:
        if "--render-only" not in sys.argv:
            if not force and 2 <= now_ct.hour < 10:
                return
            tick(day, now_utc)
            prune()
        publish(day)
    except Exception:
        log("ERROR " + traceback.format_exc().replace("\n", " | ")[-800:])


if __name__ == "__main__":
    main()
