"""S2 tradability read from the live-gameline ledger (2026-12-24, college-basketball owner). Read-only, no outcomes.
Usage: python scripts/ncaab_s2_tradability_ledger_read.py <dir of per-day full-spreads jsonl> 12-08 12-09 ...
Input: ledger rows filtered with grep to segment full + market spreads (ssh syndicate-ro grep), one file per day named MM-DD.jsonl."""
import json,glob,collections,statistics as st,sys
from datetime import datetime as D
def ts(x):
    try: return D.fromisoformat(x.replace(" ","T")).timestamp() if x else None
    except Exception: return None
dates=sys.argv[2:]; base=sys.argv[1]
rows=[]
for d in dates:
    for l in open(f"{base}/{d}.jsonl"):
        r=json.loads(l)
        if r.get("game_state")!="live": continue
        rows.append((ts(r["recorded_at"]),r))
rows.sort(key=lambda x:x[0])
byev=collections.defaultdict(list)
for t,r in rows: byev[r["event_id"]].append((t,r))
seen=set(); flags=[]
for t,r in rows:
    e=r.get("edge_pp"); a=r.get("quote_age_seconds")
    if e is None or a is None or abs(e)<10 or a>30: continue
    home=e>0; line=r["line"]; team=r["home_team"] if home else r["away_team"]; tl=line if home else -line
    k=(r["event_id"],team,tl)   # team-keyed first sighting (labels may flip; good enough)
    if k in seen: continue
    seen.add(k); flags.append((t,r,home))
print("flags",len(flags),"games",len({r['event_id'] for _,r,_ in flags}))
books=collections.Counter(r.get("books_key") for _,r,_ in flags); print("books",books.most_common(8))
# age buckets
def bucket(a): return "<10" if a<10 else "10-20" if a<20 else "20-30"
bk=collections.defaultdict(list)
for t,r,h in flags: bk[bucket(r["quote_age_seconds"])].append(abs(r["edge_pp"]))
for b,v in sorted(bk.items()): print("age",b,"n",len(v),"mean edge %.1f"%st.mean(v))
# state vs quote lead
lead=[]
for t,r,h in flags:
    s=ts(r.get("live_state_as_of")); q=ts(r.get("quote_updated_at"))
    if s and q: lead.append(s-q)
print("state_as_of - quote_updated_at (s): n",len(lead),"median %.0f p10 %.0f p90 %.0f"%(st.median(lead),sorted(lead)[len(lead)//10],sorted(lead)[len(lead)*9//10]))
# persistence: for each flag, later rows same event, same line, same book family
persist={}
for lab,win in (("30s",30),("60s",60),("120s",120)):
    ok=tot=0
    for t,r,h in flags:
        later=[x for tt,x in byev[r["event_id"]] if t<tt<=t+win+1e-9 and x["line"]==r["line"]]
        near=[x for tt,x in byev[r["event_id"]] if t+win-10<=tt<=t+win+30]
        tot+=1
        if any(x["line"]==r["line"] for x in near): ok+=1
    print(f"line still quoted ~{lab} later (any book, rows in [{win-10},{win+30}] s): {ok}/{tot} = {ok/tot:.2f}")
# edge at the next quote on same event x same line; and by same book
dl=[];e1=[];held=0;same_line_next=0;mv=[];same_book_next=0;n=0
for t,r,h in flags:
    nxt=[(tt,x) for tt,x in byev[r["event_id"]] if tt>t+0.5 and x.get("edge_pp") is not None]
    if not nxt: continue
    n+=1
    tt,x=nxt[0]
    dl.append(tt-t)
    if x["line"]==r["line"]:
        same_line_next+=1
        e1.append((x["edge_pp"] if h else -x["edge_pp"]))
        mv.append((x["market_fair_prob"]-r["market_fair_prob"])*(1 if h else -1)*100)
        if x.get("books_key")==r.get("books_key"): same_book_next+=1
print("next priced row: n",n,"median delay %.0f s"%st.median(dl),"same line %.2f"%(same_line_next/n),"same line AND same book %.2f"%(same_book_next/n))
print("edge at next same-line quote (flagged-side pp): median %.1f mean %.1f; fair moved toward flagged side by mean %.2f pp"%(st.median(e1),st.mean(e1),st.mean(mv)))
# score change between flag and next row
ch=0;m=0
for t,r,h in flags:
    nxt=[x for tt,x in byev[r["event_id"]] if tt>t+0.5]
    if not nxt: continue
    m+=1; x=nxt[0]
    if (x.get("home_score"),x.get("away_score"))!=(r.get("home_score"),r.get("away_score")): ch+=1
print("score changed by next row: %d/%d"%(ch,m))
print("---- main-line hold (rows are the MAIN spread; a different line in a later row = the main line moved)")
hold=[];back=0;n2=0;gaps=[]
for t,r,h in flags:
    evrows=[(tt,x) for tt,x in byev[r["event_id"]] if tt>=t]
    # time until first row whose line differs (home frame)
    ch=next(((tt,x) for tt,x in evrows if x["line"]!=r["line"]),None)
    same=[tt for tt,x in evrows if x["line"]==r["line"]]
    # rows with same line are contiguous run?
    run_end=t
    for tt,x in evrows:
        if x["line"]!=r["line"]: break
        run_end=tt
    hold.append((run_end-t, (ch[0]-t) if ch else None))
rl=sorted(h[0] for h in hold)
print("flag line observed unchanged for (first flag row -> last consecutive same-line row): median %.0f p25 %.0f p75 %.0f s"%(st.median(rl),rl[len(rl)//4],rl[len(rl)*3//4]))
cl=sorted(h[1] for h in hold if h[1] is not None)
print("time to first row with a different main line: n %d median %.0f p25 %.0f p75 %.0f s"%(len(cl),st.median(cl),cl[len(cl)//4],cl[len(cl)*3//4]))
# cadence of rows for same event (any line)
cad=[]
for e,v in byev.items():
    for a,b in zip(v,v[1:]): cad.append(b[0]-a[0])
cad.sort(); print("ledger row cadence per event (full spreads): median %.0f p90 %.0f s"%(cad[len(cad)//2],cad[len(cad)*9//10]))
print("---- snapshot persistence (snapshots = distinct recorded_at within 1 s per event)")
snaps={}
for e,v in byev.items():
    s=[];last=None
    for t,x in v:
        if last is None or t-last>1.0: s.append(t)
        last=t
    snaps[e]=s
cad=sorted(b-a for s in snaps.values() for a,b in zip(s,s[1:]))
print("snapshot cadence per event: median %.0f p90 %.0f s"%(cad[len(cad)//2],cad[len(cad)*9//10]))
for W in (15,45,90,180):
    avail=tot=0;ed=[];sc=0
    for t,r,h in flags:
        nxt=next((s for s in snaps[r["event_id"]] if s>=t+W),None)
        if nxt is None: continue
        tot+=1
        m=[x for tt,x in byev[r["event_id"]] if abs(tt-nxt)<=1.0 and x["line"]==r["line"]]
        if m:
            avail+=1
            x=m[0]
            if x.get("edge_pp") is not None: ed.append(x["edge_pp"] if h else -x["edge_pp"])
    print(f"first snapshot >= +{W}s: flagged line still listed {avail}/{tot} = {avail/tot:.2f}; edge there median {st.median(ed):.1f} mean {st.mean(ed):.1f} (n {len(ed)})")
