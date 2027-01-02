"""/api/ask/leads: the leads file as written, or an empty list (display only)."""
import json


def test_leads_route_serves_the_file_and_never_fails(tmp_path, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    (tmp_path / "scenario").mkdir()
    c = app.test_client()
    assert c.get("/api/ask/leads").get_json() == {"schema": None, "leads": []}                      # no file
    (tmp_path / "scenario" / "leads.json").write_text("{broken")
    assert c.get("/api/ask/leads").get_json() == {"schema": None, "leads": []}                      # broken file
    (tmp_path / "scenario" / "leads.json").write_text(json.dumps({"schema": "other", "leads": [1]}))
    assert c.get("/api/ask/leads").get_json() == {"schema": None, "leads": []}                      # another schema
    doc = {"schema": "lead_cards_v1", "leads": [{"id": "a", "title": "t", "bet": "b", "stage": "watch"}]}
    (tmp_path / "scenario" / "leads.json").write_text(json.dumps(doc))
    r = c.get("/api/ask/leads")
    assert r.get_json() == doc and r.headers["Cache-Control"] == "no-store"
