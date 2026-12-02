"""Owner Watch panel adapter for area `evaluation` (owner lane product-optimization-program, 12-02). Read-only; betting change: no.
Builder calls render(ctx, out_dir, ct_str); the work is in evaluation_panel_impl.render(data_root, now_utc)."""
from __future__ import annotations

import evaluation_panel_impl as _impl

NEEDS = ("Did the nightly scorecard grade and settle cleanly; are the overlays the board ranks with about to expire; "
         "per sport, is the model beating the market and is staked EV being realised; what changed overnight; live money.")
FEEDS = [("daily optimizer", "reports/model_scorecard/model_scorecard_optimizer.json", 30),
         ("optimizer overlay (rank/stake)", "reports/model_scorecard/model_scorecard_optimizer_overlay.json", 30),
         ("cell calibration #847", "reports/model_scorecard/model_cell_calibration.json", 30),
         ("measured bucket skill", "reports/model_scorecard/measured_bucket_skill_overlay.json", 30)]


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    return _impl.render(ctx["root"], ctx["now"])
