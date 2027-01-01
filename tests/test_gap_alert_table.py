import json

from scripts import gap_alert_table as T


def test_table_counts_hits_at_alert_and_at_45_s_and_closer(tmp_path):
    ev = [{"event": "alert", "key": "gap_total:ncaaw:1:g:under:0", "league": "ncaaw", "seg": "g", "direction": "under", "line": 150.5},
          {"event": "gap_line_45", "key": "gap_total:ncaaw:1:g:under:0", "line": 152.5},
          {"event": "result", "key": "gap_total:ncaaw:1:g:under:0", "final_total": 148.0, "closer": "ours"},
          {"event": "alert", "key": "gap_total:ncaaw:2:g:over:0", "league": "ncaaw", "seg": "g", "direction": "over", "line": 150.5},
          {"event": "result", "key": "gap_total:ncaaw:2:g:over:0", "final_total": 140.0, "closer": "market"},
          {"event": "alert", "key": "gap_total_h:nbalive:3:h1:over:0", "league": "nbalive", "seg": "h1", "direction": "over", "line": 70.5}]
    p = tmp_path / "log.jsonl"; p.write_text("\n".join(json.dumps(e) for e in ev))
    t = T.table(*T.rows(p))
    d = t[("ncaaw", "g")]
    assert (d["fired"], d["graded"], d["hit"], d["hit45"], d["n45"], d["closer"]) == (2, 2, 1, 1, 1, 1)
    assert t[("nbalive", "h1")]["fired"] == 1 and t[("nbalive", "h1")]["graded"] == 0
