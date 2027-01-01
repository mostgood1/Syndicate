"""Men's college late-game lookup rows. Input: ncaab_source/data/pbp_corpus/pbp_corpus_2026.jsonl.gz (ESPN play-by-play, 2025-26 season).
Output: mens_late_game_spots.csv, one row per (game, spot). Spot = first play in the 2nd half with clock <= spot_clock_s.
rem_points = final total (OT INCLUDED, from the corpus final score) minus the score at the spot. Regular-season games only (phase == regular)."""
import gzip, json, csv, sys
src = sys.argv[1]; out = sys.argv[2]
SPOTS = (600, 420, 308, 242, 183, 137, 60)
with open(out, 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['game_id','date','conference_game','neutral','spot_clock_s','home_score','away_score','margin_abs','total_at_spot','final_home','final_away','ot','rem_points'])
    for l in gzip.open(src, 'rt'):
        g = json.loads(l)
        if g['phase'] != 'regular': continue
        pl = g['plays']; fh, fa = g['home']['score'], g['away']['score']
        ot = len(g['home'].get('linescores', [])) > 2
        for s in SPOTS:
            sel = next((p for p in pl if p[1] == 2 and p[2] <= s), None)
            if sel is None: continue
            h, a = sel[3], sel[4]
            w.writerow([g['game_id'], g['date'], g['conference_game'], g['neutral'], s, h, a, abs(h-a), h+a, fh, fa, int(ot), fh+fa-h-a])
