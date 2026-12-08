import json,time,urllib.request,hashlib
U='http://127.0.0.1:10000/api/intelligence/query'
body={"question":"What are the best opportunities right now?","slim_aliases":True,"drop_row_diagnostics":True,"row_refs":True}
def q():
    t=time.time()
    r=urllib.request.urlopen(urllib.request.Request(U,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=120)
    raw=r.read(); d=json.loads(raw)
    return dict(t=time.strftime('%H:%M:%S'),s=round(time.time()-t,2),bytes=len(raw),version=str(d.get('version') or d.get('response_hash'))[:12],state=d.get('state_last_updated'))
out=[q()]; time.sleep(5); out.append(q()); time.sleep(60); out.append(q()); time.sleep(60); out.append(q())
for o in out: print(o)
