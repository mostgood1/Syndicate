import json,sys,collections,datetime
S=sys.argv[1]
def dec(a): return 1+a/100 if a>0 else 1+100/abs(a)
def iso(s):
    return datetime.datetime.fromisoformat(str(s).replace("Z","+00:00")).replace(tzinfo=None)
# graded
g=json.load(open(S+"/sss.json"))["graded"]
graded={}
for key,v in g.items():
    r=v["row"]
    if r.get("phase")!="pregame": continue
    graded[(r["sport"],r["k"])]=r
print("graded pregame",len(graded),file=sys.stderr)
# close
close={}
for line in open(S+"/pl.jsonl"):
    r=json.loads(line)
    sp,ev,mk,seg,pl,sd,ln=(r["k"].split("|")+[""]*7)[:7]
    k=f"{ev}|{mk}|{pl}|{seg}|{sd}|{ln}"
    cur=close.get((sp,k))
    if cur is None or r["lt"]>cur["lt"]: close[(sp,k)]=r
print("close",len(close),file=sys.stderr)
# sg earliest pregame
first={}
for line in open(S+"/sg.jsonl"):
    try: r=json.loads(line)
    except: continue
    if r.get("gs")!="pregame": continue
    key=(r["sport"],r["k"])
    if key not in first or r["t"]<first[key]["t"]: first[key]=r
print("sg first pregame",len(first),file=sys.stderr)
out=open(S+"/joined.jsonl","w"); n=0
for key,r in first.items():
    gr=graded.get(key)
    if not gr or gr.get("pnl") is None: continue
    c=close.get(key)
    px=r["px"]; d=dec(px)
    row={"sport":r["sport"],"k":r["k"],"event":r["k"].split("|")[0],"bk":r["bk"],"kind":r["kind"],"market":gr.get("market"),"family":gr.get("family"),
         "px":px,"ev":r["ev"],"fp":r["fp"],"bq":r["bq"],"ba":r["ba"],"t":r["t"],"ct":r["ct"],"pnl":gr["pnl"],"y":gr["y"],"date":gr["date"],"fm":r.get("fm"),"me":r.get("me")}
    row["mins"]=(iso(r["ct"])-iso(r["t"])).total_seconds()/60
    if c:
        row["pm_close"]=c["last"]["pm"]; row["close_gap_min"]=(iso(c["ct"])-iso(c["lt"])).total_seconds()/60 if c.get("ct") else None
        row["lt"]=c["lt"]; row["two"]=c["last"]["two"]
        if c["last"]["pm"] is not None: row["ev_close"]=100*(c["last"]["pm"]*d-1)
        # best price move
        if c["last"]["px"] and c["first"]["px"]:
            row["bestpx_last"]=c["last"]["px"][0][1]
    out.write(json.dumps(row)+"\n"); n+=1
print("joined",n,file=sys.stderr)
