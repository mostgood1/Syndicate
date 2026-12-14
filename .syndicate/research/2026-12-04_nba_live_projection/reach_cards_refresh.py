import os, sys, importlib.util
from pathlib import Path
os.environ["SYNDICATE_NBA_CARDS_SIM_DETAIL_REFRESH"] = "shadow"
sys.path.insert(0, "/home/amyn/tmp_kot/code2")
spec = importlib.util.spec_from_file_location("rnop", "/mnt/c/tmp/oversight_nba_live/rnop.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
P = Path("/home/amyn/syndicate-prod/data/nba_source/data/processed")
for ds in ("2026-11-21", "2026-11-30", "2026-12-06", "2026-12-07"):
    f = P / f"cards_sim_detail_{ds}.json"; b = f.read_bytes(); t = f.stat().st_mtime_ns
    n = m._refresh_resimmed_cards_sim_detail_games(path=f, processed_root=P, date_str=ds)
    assert f.read_bytes() == b and f.stat().st_mtime_ns == t
    print(ds, "would_replace", n, "file untouched")
