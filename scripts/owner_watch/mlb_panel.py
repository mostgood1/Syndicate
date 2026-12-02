"""Owner Watch panel adapter for area `mlb` (owner lane product-optimization-program, 12-02). Read-only; betting change: no.
Builder calls render(ctx, out_dir, ct_str); the work is in mlb_panel_impl.render(data_root, now_utc)."""
from __future__ import annotations

import mlb_panel_impl as _impl

NEEDS = ("Off-season (ended 10-31): nothing MLB should still be writing, and the last slate's artifacts must stay "
         "intact for spring. Evaluation is caretaker until an MLB owner lane exists.")


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    return _impl.render(ctx["root"], ctx["now"])
