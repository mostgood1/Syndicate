"""Route exposure audit: every Flask rule, what it shows or changes, and who can reach it today and in public mode.

Read-only: it builds the app on a scratch data root and never calls a handler.

    python scripts/route_exposure_audit.py            # markdown to stdout
    python scripts/route_exposure_audit.py --check    # exit 1 if a changing route is reachable without sign-in in public mode
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Routes known to CHANGE something or SPEND credits, by (method-agnostic) path. GETs that launch work are listed here
# because a GET is the easiest one to trigger from another site's <img> tag.
SPENDS = {
    "/intelligence/run": "GET launches a refresh run (worker job, odds credits)",
    "/ops/odds-refresh/run": "POST starts an odds refresh (odds credits)",
    "/ops/odds-refresh/cancel": "POST cancels an odds refresh",
}
MONEY_WORDS = ("portfolio", "bet-slip", "placed", "ledger", "funnel/log", "/api/ops", "/ops")
CHANGES_WORDS = ("placed", "posted", "funnel/log", "settings", "limits", "/bets", "cancel", "run", "cards")


def protection_today(rule: str, endpoint: str) -> str:
    if rule in ("/healthz",) or rule.startswith("/static"):
        return "open (by design)"
    if rule.startswith(("/portfolio", "/api/portfolio")):
        return "portfolio login (required when hosted)" if not rule.endswith("/login") else "open (login page)"
    if rule.startswith("/api/ops") or endpoint.startswith("ops.") and not endpoint.startswith(("ops_dashboards", "ops_status")):
        return "ops token"
    if endpoint.startswith(("ops_dashboards.", "ops_status.")):
        return "portfolio login (ops_status also needs SYNDICATE_OPS_STATUS=1)"
    return "NONE"


def what(rule: str, methods: str) -> tuple[str, str]:
    shows = "balances/bets/operations" if any(w in rule for w in MONEY_WORDS) else "model data"
    if rule in SPENDS:
        return shows, "SPENDS: " + SPENDS[rule]
    if methods != "GET":
        if any(w in rule for w in CHANGES_WORDS):
            return shows, "CHANGES state (ledger/settings/log)"
        return shows, "writes a log or answers a query (no bet, no credits found)"
    return shows, "read only"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    os.environ["SYNDICATE_DATA_ROOT"] = tempfile.mkdtemp(prefix="route_audit_")
    os.environ["SYNDICATE_SITE_AUTH"] = ""
    from syndicate.app import app
    from syndicate.features.shared import site_auth as sa

    rows, bad = [], []
    for r in sorted(app.url_map.iter_rules(), key=lambda x: str(x)):
        rule = str(r)
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            path = re.sub(r"<[^>]+>", "x", rule)
            shows, effect = what(rule, m)
            anon = sa.decide(None, m, path)
            guest = sa.decide("guest", m, path)
            rows.append((m, rule, protection_today(rule, r.endpoint), shows, effect, anon, guest))
            if effect != "read only" and anon == "allow" and not sa.is_open_path(path):
                bad.append((m, rule))
            if effect.startswith(("CHANGES", "SPENDS")) and guest == "allow":
                bad.append((m, rule + " (guest)"))
    if args.check:
        for m, p in bad:
            print("EXPOSED", m, p)
        return 1 if bad else 0
    print("| method | route | protection today (site auth off) | shows | effect | public mode, signed out | public mode, guest |")
    print("|---|---|---|---|---|---|---|")
    for m, rule, prot, shows, effect, anon, guest in rows:
        print(f"| {m} | `{rule}` | {prot} | {shows} | {effect} | {'sign-in' if anon == 'login' else anon} | {guest} |")
    unprot = [x for x in rows if x[2] == "NONE" and x[4] != "read only"]
    print(f"\n{len(rows)} method/route pairs; {len(unprot)} change or spend with NO protection today (site auth off).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
