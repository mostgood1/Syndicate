"""`cancel_order`: the capability that did not exist when it was needed.

Measured 2026-08-30: a restated `commence_time` minted a second `position_key`
for a bet already placed, and ~$9.12 rested at Polymarket as two legs where one
was intended. **There was no cancel path at all**, so retiring the surplus leg
required a human on the venue's own Orders screen. A second duplicate pair had
already FILLED before anyone looked.

Every test here monkeypatches the venue. Nothing in this file contacts
Polymarket, and the module must not either unless `execute=True`.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import polymarket_us_orders as mod

RESTING = {
    "id": "C6HN0XD92KDE",
    "status": "ORDER_STATUS_OPEN",
    "clientOrderId": "0f0e2a675e86ed5589a9d913",
    "marketSlug": "tsc-mlb-lad-det-2026-08-30-7pt5",
    "cumQuantity": 0,
    "quantity": 5.44,
}


def _venue(monkeypatch, order=RESTING, *, sends: list | None = None, fail_read=False):
    """Stand in for the signed venue client, recording any WRITE it is asked
    to make so a test can assert the module stayed read-only."""
    import syndicate.features.shared.polymarket_us_auth as auth

    monkeypatch.setattr(auth, "credentials_present", lambda: True)

    def signed_request(method, url, **kw):
        if method == "GET":
            if fail_read:
                raise RuntimeError("http_503")
            return dict(order)
        if sends is not None:
            sends.append((method, url, kw.get("body")))
        return {"ok": True}

    monkeypatch.setattr(auth, "signed_request", signed_request)
    return sends


def test_the_DEFAULT_is_a_dry_run_and_sends_NOTHING(monkeypatch):
    """Safe by default. A cancel adapter whose default action is to cancel is
    one keystroke from retiring the wrong leg."""
    sends: list = []
    _venue(monkeypatch, sends=sends)

    out = mod.cancel_order("C6HN0XD92KDE")

    assert out["status"] == "dry_run"
    assert sends == [], "a dry run contacted the venue with a write"
    # And it still reports what it WOULD do, or the dry run is useless.
    assert out["method"] == "POST"
    assert out["url"].endswith("/v1/order/C6HN0XD92KDE/cancel")
    assert out["body"] == {"marketSlug": "tsc-mlb-lad-det-2026-08-30-7pt5"}
    assert out["client_order_id"] == "0f0e2a675e86ed5589a9d913"


def test_execute_TRUE_actually_sends_the_cancel(monkeypatch):
    """off != on. A guard that never fires and an adapter that never sends are
    the same defect, and this repo shipped three inert guards today."""
    sends: list = []
    _venue(monkeypatch, sends=sends)

    out = mod.cancel_order("C6HN0XD92KDE", execute=True)

    assert out["status"] == "sent"
    assert len(sends) == 1
    method, url, body = sends[0]
    # THE DOCUMENTED ROUTE (docs.polymarket.us cancel-order), not the old DELETE guess.
    assert method == "POST"
    assert url.endswith("/v1/order/C6HN0XD92KDE/cancel")
    assert body == {"marketSlug": "tsc-mlb-lad-det-2026-08-30-7pt5"}


def test_a_FILLED_order_is_REFUSED(monkeypatch):
    """The money already moved. Cancelling is meaningless and the request would
    be a write against a settled position -- refuse rather than find out."""
    sends: list = []
    _venue(monkeypatch, dict(RESTING, status="ORDER_STATUS_FILLED", cumQuantity=5.44), sends=sends)

    out = mod.cancel_order("C6HN0XD92KDE", execute=True)

    assert out["status"] == "refused"
    assert "not_cancellable" in out["reason"]
    assert sends == [], "a filled order was sent a cancel"


@pytest.mark.parametrize("status", ["ORDER_STATUS_CANCELED", "ORDER_STATUS_EXPIRED",
                                    "ORDER_STATUS_REJECTED"])
def test_other_terminal_states_are_refused_too(monkeypatch, status):
    """Prefixed enums, matched as substrings -- this venue returns
    `ORDER_STATUS_CANCELED`, never `canceled`."""
    sends: list = []
    _venue(monkeypatch, dict(RESTING, status=status), sends=sends)
    assert mod.cancel_order("C6HN0XD92KDE", execute=True)["status"] == "refused"
    assert sends == []


def test_a_CLIENT_ORDER_ID_MISMATCH_refuses_the_write(monkeypatch):
    """THE WRONG-LEG GUARD, and the reason this function reads before it writes.

    A duplicate pair is two orders on the same market, side and line, differing
    only in id and stake. Cancelling the wrong one keeps the unintended bet AND
    destroys the intended one -- strictly worse than doing nothing. An id copied
    from a log or a screenshot is exactly the input that lands on the wrong row.
    """
    sends: list = []
    _venue(monkeypatch, sends=sends)

    out = mod.cancel_order(
        "C6HN0XD92KDE", execute=True, expect_client_order_id="THE-OTHER-LEG"
    )

    assert out["status"] == "refused"
    assert "client_order_id_mismatch" in out["reason"]
    assert sends == [], "a mismatched expectation still sent the cancel"


def test_a_MARKET_SLUG_MISMATCH_refuses_the_write(monkeypatch):
    sends: list = []
    _venue(monkeypatch, sends=sends)

    out = mod.cancel_order(
        "C6HN0XD92KDE", execute=True, expect_market_slug="tsc-mlb-hou-nyy-2026-08-26"
    )

    assert out["status"] == "refused"
    assert "market_slug_mismatch" in out["reason"]
    assert sends == []


def test_MATCHING_expectations_do_not_block_a_real_cancel(monkeypatch):
    """The guards must not refuse the correct call, or an operator learns to
    stop passing them -- which removes the protection entirely."""
    sends: list = []
    _venue(monkeypatch, sends=sends)

    out = mod.cancel_order(
        "C6HN0XD92KDE",
        execute=True,
        expect_client_order_id="0f0e2a675e86ed5589a9d913",
        expect_market_slug="tsc-mlb-lad-det-2026-08-30-7pt5",
    )

    assert out["status"] == "sent"
    assert len(sends) == 1


def test_a_FAILED_READ_is_NOT_permission_to_write(monkeypatch):
    """Absence in a failed read is not absence at the venue -- the same rule
    `reconcile_live_orders` applies before modifying any record. If we cannot
    see what the order is, we must not cancel it."""
    sends: list = []
    _venue(monkeypatch, sends=sends, fail_read=True)

    out = mod.cancel_order("C6HN0XD92KDE", execute=True)

    assert out["status"] == "error"
    assert "read_failed" in out["reason"]
    assert sends == [], "a cancel was sent after the read failed"


def test_absent_credentials_skip_rather_than_raise(monkeypatch):
    import syndicate.features.shared.polymarket_us_auth as auth

    monkeypatch.setattr(auth, "credentials_present", lambda: False)
    out = mod.cancel_order("C6HN0XD92KDE", execute=True)
    assert out["status"] == "skipped"
    assert out["reason"] == "credentials_absent"


def test_an_empty_order_id_is_refused_before_any_call(monkeypatch):
    sends: list = []
    _venue(monkeypatch, sends=sends)
    assert mod.cancel_order("  ", execute=True)["status"] == "refused"
    assert sends == []


def test_the_cancel_route_is_overridable_without_a_deploy(monkeypatch):
    """Documented since 2026-09-11 (`POST /v1/order/{orderId}/cancel`), and
    still correctable by env, because a documented route has moved before.
    `{order_id}` is substituted; a bare prefix gets the documented shape."""
    monkeypatch.setenv("POLYMARKET_US_ORDER_CANCEL_PATH", "/v2/order/{order_id}/cancel")
    assert mod._order_cancel_url("ABC").endswith("/v2/order/ABC/cancel")
    monkeypatch.setenv("POLYMARKET_US_ORDER_CANCEL_PATH", "/v1/order")
    assert mod._order_cancel_url("ABC").endswith("/v1/order/ABC/cancel")


def test_an_order_with_no_market_slug_is_refused_because_the_cancel_needs_one(monkeypatch):
    """The documented cancel carries `marketSlug`. Sending it empty would be a
    guess about what the venue does with a blank field, on a write."""
    sends: list = []
    _venue(monkeypatch, dict(RESTING, marketSlug=""), sends=sends)
    out = mod.cancel_order("C6HN0XD92KDE", execute=True)
    assert out["status"] == "refused" and "market_slug_unknown" in out["reason"]
    assert sends == []


#: The ONE automatic caller whose argument has been made (see the test below).
#: Adding a path here is the act of making that argument for a new caller.
_ARGUED_AUTOMATIC_CANCEL_CALLERS = ["syndicate/features/shared/polymarket_stale_cancel.py"]


def test_the_POLYMARKET_cancel_has_no_automatic_caller_beyond_the_argued_stale_cancel():
    """One automatic caller, argued; any other one fails here until it is argued too.

    Kalshi already HAS an automatic cancel: `execution_ledger._cancel_stale_resting`
    pulls resting orders past an age and price-band rule, bounded by
    `SYNDICATE_EXECUTION_MAX_CANCELS` and logged by name. That function's own
    reasoning is: *"Cancelling costs nothing at Kalshi -- an unfilled order carries
    no fee -- so the asymmetry runs the right way: a cancel we should not have made
    costs a re-place, a fill we should not have taken costs the stake."*

    Until 2026-11-28 nobody had established that Polymarket charges nothing to
    cancel, so this test asserted NO automatic caller (its fee model had been
    falsified at low prices, and importing the asymmetry argument on faith was the
    move this file exists to catch).

    **ESTABLISHED 2026-11-28 (lane `polymarket-stale-cancel`):** Polymarket US's fee
    schedule (https://docs.polymarket.us/fees, effective 2026-11-25 9:45 PM ET, read
    2026-11-28) answers "Do I pay fees when my order is canceled or expires?" with
    "No. Fees are only charged when a trade executes" -- a cancelled, expired or
    rejected order is charged nothing. The asymmetry therefore holds at Polymarket
    too. One caveat travels with it: the fee COEFFICIENT is fixed when an order is
    inserted, so a re-place after a cancel pays the schedule in force at the
    re-place.

    The argued caller is `polymarket_stale_cancel.py` (default OFF behind
    `SYNDICATE_POLYMARKET_STALE_CANCEL`). It makes no duplicate-leg judgement: it
    names one order WE placed, a taker order resting untouched >= 15 min whose price
    the book has left, and `cancel_order` still reads first and refuses a filled,
    cancelled, expired or mismatched order. Choosing WHICH leg of a duplicate pair to
    retire stays a human judgement about sizing intent -- a caller that does that is
    a different argument, and this test fails until it is made.
    """
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parents[1]
    callers = []
    for path in list((root / "pipeline").rglob("*.py")) + list((root / "syndicate").rglob("*.py")):
        if path.name == "polymarket_us_orders.py":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        # A WORD match: Kalshi's order body has a `cancel_order_on_pause` field,
        # and `execution_exits` imports `_read_book` from this module -- a
        # substring match called that a Polymarket cancel caller (2026-10-20).
        if "polymarket_us_orders import" in text and re.search(r"\bcancel_order\b", text):
            callers.append(path.relative_to(root).as_posix())
        elif "polymarket_us_orders.cancel_order(" in text:
            callers.append(path.relative_to(root).as_posix())
    assert sorted(callers) == sorted(_ARGUED_AUTOMATIC_CANCEL_CALLERS), (
        "the Polymarket cancel's automatic callers changed: found "
        f"{sorted(callers)}, argued {_ARGUED_AUTOMATIC_CANCEL_CALLERS} -- a new caller needs "
        "its own argument (see docstring); a removed one should leave the allowlist"
    )


def test_the_argued_stale_cancel_caller_is_still_default_OFF(monkeypatch):
    """The allowlist above argued a caller that does nothing unless switched on.

    Absent, blank and unknown values must all read OFF, so the allowlisting cannot
    by itself turn a cancel on anywhere.
    """
    from syndicate.features.shared import polymarket_stale_cancel as stale

    monkeypatch.delenv(stale.ENV, raising=False)
    assert stale.mode() == stale.MODE_OFF
    for raw in ("", "  ", "bogus", "OFFF", "off"):
        monkeypatch.setenv(stale.ENV, raw)
        assert stale.mode() == stale.MODE_OFF, raw
