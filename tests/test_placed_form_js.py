"""The shared "I placed a bet" form: payload building, the server's replies, the sentence test, and the desk's handling of bets we do not grade."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node not installed")


def run(js):
    code = (
        "const P=require(%r);const D=require(%r);" % (str(ROOT / "syndicate/static/desk/placed_form.js"), str(ROOT / "syndicate/static/desk/live_desk.js"))
        + js
    )
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_card_form_builds_the_payload_and_asks_for_what_is_missing():
    r = run("""const ctx={league:'ncaamb',gameId:'401',away:'A',home:'B'};
console.log(JSON.stringify([P.payload({side:'under',line:'146.5',price:'-110',stake:'$250',seg:'h1',book:'DraftKings',boosted:true},ctx),
 P.payload({side:'',line:'',price:'',stake:''},ctx)]))""")
    b = r[0]["body"]
    assert (b["league"], b["game_id"], b["seg"], b["side"], b["line"], b["price"], b["stake"], b["book"], b["boosted"]) == ("ncaab", "401", "h1", "under", 146.5, -110, 250, "DraftKings", True)
    assert "over or under" in r[1]["why"] and "stake" in r[1]["why"]


def test_something_else_and_sentence_forms():
    r = run("""console.log(JSON.stringify([P.payload({other:true,text:'Louisville -3.5',price:'+450',stake:'20'},{}),P.payload({other:true,text:'x',price:'',stake:''},{}),
 P.payload({text:'under 146.5 at -110 for $250'},{}),P.looksLikePlaced('I placed under 146.5 at -110'),P.looksLikePlaced('I took over 61'),P.looksLikePlaced('who wins?'),P.looksLikePlaced('I bet Minnesota -8.5 at -110 for $100'),P.looksLikePlaced('I took a Lawrence prop parlay +450 $50'),P.looksLikePlaced('I bet $50 at +381')]))""")
    assert r[0]["body"]["kind"] == "other" and r[0]["body"]["price"] == 450 and r[0]["body"]["book"] == "Fanatics"
    assert "price" in r[1]["why"]
    assert r[2]["body"]["text"].startswith("I placed ")
    assert r[3:] == [True, True, False, True, True, False]


def test_reply_views():
    r = run("""console.log(JSON.stringify([P.replyView({saved:true,selection:'Under 146.5 A @ B (Full game)',grading:'not graded: mark it won or lost yourself',id:'ask:1'}),
 P.replyView({saved:false,ask:'which_game',why:'Which one?',choices:[{league:'ncaab',game_id:'1',label:'A @ B'}]}),
 P.replyView({saved:false,ask:'duplicate',why:'again?'}),P.replyView({saved:false,why:'I could not find that game'}),P.replyView(null)]))""")
    assert r[0]["kind"] == "saved" and "not graded" in r[0]["text"]
    assert r[1]["kind"] == "which_game" and r[1]["choices"][0]["game_id"] == "1"
    assert r[2]["kind"] == "duplicate"
    assert r[3]["kind"] == "error" and r[3]["text"].startswith("Not saved")
    assert r[4]["kind"] == "error"


def test_desk_keeps_unGraded_bets_until_marked_and_shows_the_form_for_the_owner():
    r = run("""const now=Date.parse('2026-12-31T22:00:00Z');
const list=[{id:'ask:1',selection:'Louisville -3.5',kind:'other',manual:true,odds:450,stake:20,result:'not graded yet',saved_at:'2026-12-29T10:00:00Z'},
 {id:'ask:2',selection:'Under 5.5 A @ B (Full game)',league:'nhl',odds:-110,stake:50,result:'open',saved_at:'2026-12-28T10:00:00Z',event_id:'9'},
 {id:'ask:3',selection:'Parlay',manual:true,odds:300,stake:5,result:'won',final_source:'marked by you',profit:15,saved_at:'2026-12-30T10:00:00Z'}];
const sp=D.splitBets(list,now,[],{});
console.log(JSON.stringify({live:sp.live.map(x=>x.id),settled:sp.settled.map(x=>x.id),open:D.formVisible({ok:true,saving:true,bets:[]}),guest:D.formVisible({ok:false}),empty:D.betsVisible({ok:true,saving:true,bets:[]})}))""")
    assert r["live"] == ["ask:1", "ask:2"] and r["settled"] == ["ask:3"]
    assert r["open"] is True and r["guest"] is False and r["empty"] is False


def test_form_uses_text_nodes_only_and_is_loaded_before_ask_js():
    src = (ROOT / "syndicate/static/desk/placed_form.js").read_text()
    assert "innerHTML" not in src and "insertAdjacentHTML" not in src
    html = (ROOT / "syndicate/templates/scenario/ask.html").read_text()
    assert html.index("placed_form.js") < html.index("scenario/ask.js")


def test_form_dom_saves_asks_which_game_and_resends_with_the_choice():
    replies = [{"saved": False, "ask": "which_game", "why": "Which one?", "choices": [{"league": "ncaab", "game_id": "402", "label": "A @ B (tonight)"}]},
               {"saved": True, "id": "ask:1", "selection": "Under 146.5 A @ B (Full game)", "grading": "graded when final"}]
    out = subprocess.run([NODE, str(ROOT / "tests/desk_fixtures/placed_dom.js"), str(ROOT / "syndicate/static/desk/placed_form.js"), json.dumps(replies)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)
    assert r["sent"][0][0] == "/api/ask/placed" and r["sent"][0][1]["game_id"] == "401" and r["sent"][0][1]["line"] == 146.5 and r["sent"][0][1]["book"] == "Fanatics"
    assert "Which one?" in r["first"] and "A @ B (tonight)" in r["first"]
    assert r["sent"][1][1]["game_id"] == "402" and r["events"] == 1 and "Saved: Under 146.5" in r["after"]
