"""Owner Watch panel adapter for area `evaluation` (owner lane product-optimization-program, 12-02). Read-only; betting change: no.
Builder calls render(ctx, out_dir, ct_str); the work is in evaluation_panel_impl.render(data_root, now_utc)."""
from __future__ import annotations

import evaluation_panel_impl as _impl

NEEDS = ("Did the nightly scorecard grade and settle cleanly; are the overlays the board ranks with about to expire; "
         "per sport, is the model beating the market and is staked EV being realised; what changed overnight; live money.")
FEEDS = [("daily optimizer", "reports/model_scorecard/model_scorecard_optimizer.json", 30),
         ("optimizer overlay (rank/stake)", "reports/model_scorecard/model_scorecard_optimizer_overlay.json", 30),
         ("cell calibration #847", "reports/model_scorecard/model_cell_calibration.json", 30),
         ("measured bucket skill", "reports/model_scorecard/measured_bucket_skill_overlay.json", 30),
         ("bet slip record", "reports/intelligence/bet_slip/record.json", 30)]


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    out = _impl.render(ctx["root"], ctx["now"])
    try:  # Bet slip per-cell record (lane product-optimization-program, 12-10): every shown pick at its book price
        try:
            import bet_slip_cells as _bsc  # installed copy sits beside this file
        except ImportError:  # repo layout: scripts/evaluation_feeds/bet_slip_cells.py
            import sys
            from pathlib import Path

            sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evaluation_feeds"))
            import bet_slip_cells as _bsc

        out += _bsc.render(ctx["root"], ctx["now"])
    except Exception as exc:  # noqa: BLE001 - one red line, the panel still builds
        out += f"<p class='bad'>bet slip record failed: {type(exc).__name__}: {exc}</p>"
    try:  # overlay changes day over day (credit cut 12-14: replaces the daily-optimizer-review task's change list)
        import optimizer_changes as _oc

        out += _oc.render(ctx["root"], ctx["now"])
    except Exception as exc:  # noqa: BLE001
        out += f"<p class='bad'>optimizer changes failed: {type(exc).__name__}: {exc}</p>"
    try:  # nightly self-tuner (plan row 13a, 12-16)
        import self_tune_section as _st

        out += _st.render(ctx["root"], ctx["now"])
    except Exception as exc:  # noqa: BLE001
        out += f"<p class='bad'>self-tuner section failed: {type(exc).__name__}: {exc}</p>"
    return out
