import json, statistics as st, math
rows = json.load(open("/home/amyn/tmp_kot/blend_rows2.json"))
for stat in ("pra", "pts"):
    v = [r for r in rows if r["stat"] == stat]
    print(stat, len(v), "hit", round(st.mean(r["y"] for r in v), 3), "pb", round(st.mean(r["pb"] for r in v), 3), "pm", round(st.mean(r["pm"] for r in v), 3))
    for lo, hi in ((0, .1), (.1, .3), (.3, .45), (.45, .55), (.55, .7), (.7, .9), (.9, 1)):
        b = [r for r in v if lo <= r["pb"] < hi]
        if len(b) > 50:
            print("  pb %.2f-%.2f n %5d hit %.3f pb %.3f pm %.3f" % (lo, hi, len(b), st.mean(r["y"] for r in b), st.mean(r["pb"] for r in b), st.mean(r["pm"] for r in b)))
