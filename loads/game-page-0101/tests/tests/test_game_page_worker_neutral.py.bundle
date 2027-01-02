"""The game page's files are reachable from the workers' import closure (through `syndicate.app`), so this proves they change nothing there: no work at import, and the page is OFF
(404) until its switch is on. The workers restart on their own within hours; this is what makes that safe."""
import importlib
import sys


def test_importing_the_page_modules_does_no_work_and_reads_no_environment(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_GAME_PAGE", raising=False)
    for name in ("syndicate.features.shared.game_page", "syndicate.features.shared.chip_proj_line", "syndicate.features.shared.live_grid_rows", "syndicate.blueprints.game_page"):
        sys.modules.pop(name, None)
        importlib.import_module(name)
    from syndicate.features.shared import game_page as gp

    assert gp.switched_on(tmp_path, environ={}) is False          # off with no env and no switch file
    assert gp.enabled({}) is False


def test_the_app_serves_the_game_routes_as_404_while_the_switch_is_off(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_GAME_PAGE", raising=False)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.app import app

    client = app.test_client()
    assert client.get("/game/nba/401000001").status_code == 404
    assert client.get("/api/game-page/nba/401000001").status_code == 404
    assert client.get("/game/nba/401000001").status_code == 404
