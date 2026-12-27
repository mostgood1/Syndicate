"""Thirty ordinary ways to type a ticket leg (props, team totals, anytime TD, spreads, nicknames, a slip) against one game; prints which got a reply
naming every part (priced, or "I left out ...: reason"). Usage: python scripts/ask_phrasings.py [base_url]  (CASES are for the 49ers-Chiefs game: edit the names for another)."""
import json
import re
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5077"


def talk(text, state=None, tap=None):
    req = urllib.request.Request(BASE + "/api/ask/talk", data=json.dumps({"text": text, "state": state, "tap": tap}).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=60))


G = "tell me about San Francisco 49ers and Kansas City Chiefs"
# (text, [tokens that must show up in the reply: one per leg named])
CASES = [
 ("Pacheco 50+ rushing yards", ["pacheco"]),
 ("McCaffrey 60+ rushing yards", ["mccaffrey"]),
 ("Purdy over 250.5 passing yards", ["purdy"]),
 ("Kittle 4+ catches", ["kittle"]),
 ("Kelce 5+ catches", ["kelce"]),
 ("Mahomes 2+ passing TDs", ["mahomes"]),
 ("Kittle 4+ catches, Kelce 5+ catches", ["kittle", "kelce"]),
 ("Kittle 4+ catches, Chiefs over 22.5", ["kittle", "chiefs"]),
 ("Kittle 4+ catches and Pacheco 50+ rushing yards", ["kittle", "pacheco"]),
 ("Chiefs team total over 22.5", ["chiefs"]),
 ("49ers over 24.5 team total", ["49ers"]),
 ("Chiefs over 22.5", ["chiefs"]),
 ("anytime TD Kittle", ["kittle"]),
 ("Kittle anytime touchdown", ["kittle"]),
 ("McCaffrey to score a touchdown", ["mccaffrey"]),
 ("Chiefs +2.5", ["chiefs"]),
 ("49ers -1.5", ["49ers"]),
 ("49ers moneyline", ["49ers"]),
 ("Chiefs to win", ["chiefs"]),
 ("under 47.5", ["47.5"]),
 ("over 47", ["47"]),
 ("Niners -2.5, Kittle 4+ catches", ["49ers", "kittle"]),
 ("Niners to win and Purdy 2+ passing TDs", ["49ers", "purdy"]),
 ("Chefs +3", ["chiefs"]),
 ("CMC 70+ rushing yards", ["mccaffrey"]),
 ("Joe Schmo 5+ catches", ["schmo"]),
 ("Deebo 60+ receiving yards", ["deebo"]),
 ("Rice Rashee 4+ catches", ["rice"]),
 ("Xavier Worthy 3+ catches, Travis Kelce 6+ catches, Purdy 250+ passing yards", ["worthy", "kelce", "purdy"]),
 ("Mahomes under 1.5 interceptions", ["mahomes"]),
]
def text_of(r):
    out=[]
    for b in r.get("blocks",[]):
        if b.get("type")=="legs": out.append(json.dumps([i.get("text") for i in b.get("items",[])]).lower())
        elif b.get("type")=="text" and "i left out" in b.get("text","").lower(): out.append(b["text"].lower())
        elif b.get("type")=="text": out.append(" ".join(l for l in b["text"].lower().split("\n") if re.search(r"\d\+|over|under|\bwin|[+-]\d", l)))
    return " ".join(out)
tot=0; ok=0; rows=[]
for text,toks in CASES:
    r0=talk(G); r=talk(text, r0.get("state"))
    s=text_of(r); miss=[t for t in toks if t not in s]
    silent = all(b.get("type")=="fallthrough" for b in r["blocks"])
    tot+=1; good = not miss; ok+=good
    rows.append((good, text, "FALLTHROUGH" if silent else "", miss))
for g,t,s,m in rows: print("OK  " if g else "MISS", t, s, m)
print(f"{ok}/{tot} acknowledged every named part")
