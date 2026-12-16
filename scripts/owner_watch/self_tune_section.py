"""Evaluation panel section: the nightly self-tuner (plan row 13a, lane product-optimization-program, 12-16).
Read-only. Reads <data root>/reports/self_tune/nightly/nightly_latest.json, kit_lines.jsonl and applied.json."""
from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path

E = html.escape
REL = "reports/self_tune"


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def render(root: str, now: dt.datetime) -> str:
    base = Path(root) / REL
    doc = _load(base / "nightly" / "nightly_latest.json")
    out = "<h3>Self-tuner (nightly, report-only)</h3>"
    if not doc:
        return out + "<p class='mute'>no nightly report yet (job self-tune-nightly loads at the next fleet ff)</p>"
    flags = []
    try:
        age_h = (now - dt.datetime.fromisoformat(str(doc.get("generated_at")).replace("Z", "+00:00"))).total_seconds() / 3600
        if age_h > 30:
            flags.append(f"report is {age_h:.0f} h old")
    except ValueError:
        flags.append("report has no readable generated_at")
    if doc.get("failures"):
        flags.append("failures: " + "; ".join(map(str, doc["failures"])))
    if doc.get("invalid"):
        flags.append("invalid declarations: " + ", ".join(doc["invalid"]))
    out += (f"<p>Run {E(str(doc.get('today')))}, rule {E(str(doc.get('rule_hash')))}, "
            f"{'APPLY' if doc.get('applied') else 'report only'}; {len(doc.get('results') or [])} tunables.</p>")
    out += "".join(f"<p class='bad'>{E(f)}</p>" for f in flags)
    rows = []
    for r in doc.get("results") or []:
        s = r.get("score") or {}
        gain = "" if s.get("gain") is None else f"{s['gain']:+.5f} [{(s.get('lo95') or 0):+.5f}, {(s.get('hi95') or 0):+.5f}]"
        cls = "good" if r.get("verdict") == "PROMOTE" else ("mute" if r.get("verdict") == "INSUFFICIENT" else "")
        cand = "-" if r.get("candidate") is None else f"{r['candidate']:.4g}"
        probe = (r.get("probe") or {}).get("verdict", "")
        rows.append(f"<tr><td>{E(r['id'])}</td><td>{E(r['impact'])}</td><td class='{cls}'>{E(r['verdict'])}</td>"
                    f"<td>{r['current']:.4g}</td><td>{cand}</td><td>{r['held_games']} g / {r['held_dates']} d</td>"
                    f"<td>{E(gain)}</td><td>{E(probe)}</td></tr>")
    out += ("<table><thead><tr><th>tunable</th><th>impact</th><th>verdict</th><th>current</th><th>candidate</th>"
            "<th>held out</th><th>gain / row [95%]</th><th>probe</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")
    kit = base / "kit_lines.jsonl"
    if kit.exists():
        lines = [json.loads(x) for x in kit.read_text(encoding="utf-8").splitlines() if x.strip()][-5:]
        if lines:
            out += "<p>Latest kit lines (need Amyn's LOAD YES in a window):</p><ul>" + "".join(
                f"<li>{E(x.get('line', ''))}</li>" for x in lines) + "</ul>"
    return out
