import sys,json
for line in sys.stdin:
    try: r=json.loads(line)
    except: continue
    last=r.get("last") or {}
    first=r.get("first") or {}
    def sl(x):
        return {"pm":(x.get("market") or {}).get("p_market"),"bq":(x.get("market") or {}).get("books_quoting"),
                "two":(x.get("market") or {}).get("two_sided"),
                "px":[(p.get("book"),p.get("american"),p.get("price_prob")) for p in (x.get("prices") or []) if p.get("role")!="venue"]}
    print(json.dumps({"k":r["k"],"ft":r.get("ft"),"lt":r.get("lt"),"n":r.get("n"),"ct":(last.get("identity") or {}).get("commence_time"),"first":sl(first),"last":sl(last)}))
