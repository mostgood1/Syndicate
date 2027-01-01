"""Dump the poll-based men's Fanatics blowout rows (late_rebuild_analyze.run_ncaab FB) game by game.
Usage: mens_fanatics_poll_rows.py WORKDIR LAG OUT_JSON"""
import sys, json, importlib.util, io, contextlib, os
W, LAG, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
here = os.path.dirname(os.path.abspath(__file__))
sys.argv = ['x', 'ncaab', W, '--lag', LAG]
spec = importlib.util.spec_from_file_location('lra', os.path.join(here, 'late_rebuild_analyze.py')); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    B, FB = m.run_ncaab()
def clean(r):
    return {k: (None if v is None else (bool(v) if isinstance(v, (bool,)) else (float(v) if hasattr(v, 'dtype') or isinstance(v, (int, float)) else v))) for k, v in r.items()}
rows = []
for r in FB:
    x = clean(r); x['espn'] = m.MATCH[r['ev']]['id']; x['final'] = m.MATCH[r['ev']]['hs'] + m.MATCH[r['ev']]['as_']; rows.append(x)
json.dump(rows, open(OUT, 'w'))
print(len(rows), 'rows;', [l for l in buf.getvalue().splitlines() if 'EXECUTABLE' in l and 'ALL' in l][:1])
