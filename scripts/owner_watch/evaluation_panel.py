"""Owner Watch panel adapter for area `evaluation` (owner lane product-optimization-program, 12-02). Read-only; betting change: no.
Builder calls render(ctx, out_dir, ct_str); the work is in evaluation_panel_impl.render(data_root, now_utc)."""
from __future__ import annotations

import evaluation_panel_impl as _impl


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    return _impl.render(ctx["root"], ctx["now"])
