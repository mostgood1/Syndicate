"""The manifest-driven page load (scripts/laptop_load_manifest.py): what it refuses, what it copies, and that a failure restores everything."""
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("llm", Path(__file__).resolve().parents[1] / "scripts" / "laptop_load_manifest.py")
llm = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(llm)


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture()
def world(tmp_path):
    """origin (bare) + a working clone with: base commit (live state), a bundle commit on main; and a separate 'live' folder."""
    origin = tmp_path / "origin.git"
    sh(tmp_path, "git", "init", "-q", "--bare", "-b", "main", str(origin))
    repo = tmp_path / "load_repo"
    sh(tmp_path, "git", "clone", "-q", str(origin), str(repo))
    sh(repo, "git", "config", "user.email", "t@t")
    sh(repo, "git", "config", "user.name", "t")

    def write(rel, data):
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode())

    write("syndicate/page.py", "VALUE = 1\n")
    write("syndicate/blueprints/web_only.py", "WEB = 1\n")
    write("syndicate/data/index.npz", bytes(range(256)))
    write("scripts/run_refresh_worker.py", "from syndicate.shared import used\n")
    write("scripts/run_live_odds_refresh_worker.py", "import syndicate.shared\n")
    write("syndicate/__init__.py", "")
    write("syndicate/shared.py", "used = 1\n")
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-qm", "base")
    base = sh(repo, "git", "rev-parse", "HEAD")
    live = tmp_path / "Syndicate"
    sh(tmp_path, "cp", "-r", str(repo), str(live))
    shutil_rm = subprocess.run(["rm", "-rf", str(live / ".git")])
    assert shutil_rm.returncode == 0
    return {"tmp": tmp_path, "repo": repo, "live": live, "base": base, "write": write, "origin": origin}


def make_bundle(w, *, py_worker_note=None, binary=b"\x00\xff\x10new", name="b1"):
    repo, write = w["repo"], w["write"]
    new = {"syndicate/blueprints/web_only.py": b"WEB = 2\n", "syndicate/data/index.npz": binary, "syndicate/shared.py": b"used = 2\n"}
    manifest = {"name": name, "base_commit": w["base"], "overlays": {}, "betting_change": False, "files": []}
    for path, data in new.items():
        old = llm.blob(repo, w["base"], path)
        entry = {"path": path, "new_sha256": llm.sha256(data), "live_sha256": llm.sha256(old)}
        if path.endswith(".py"):
            entry["worker_imported"] = path == "syndicate/shared.py"
            if entry["worker_imported"]:
                entry.update(worker_roles=sorted(llm.worker_closure(repo)[path]), worker_reason="same behaviour", worker_test="tests/t.py::t")
                if py_worker_note is not None:
                    entry.update(py_worker_note)
        manifest["files"].append(entry)
        write(f"loads/{name}/files/{path}.bundle", data)
    write(f"loads/{name}/manifest.json", json.dumps(manifest))
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-qm", "bundle")
    sh(repo, "git", "push", "-q", "origin", "HEAD:main")
    return sh(repo, "git", "rev-parse", "HEAD"), manifest


GREEN = {"full-baseline", "load-tree"}


def fetch(green):
    def fetch_json(path):
        if path.startswith("actions/runs?"):
            return {"workflow_runs": [{"id": 1}]}
        return {"jobs": [{"name": n, "conclusion": "success"} for n in green]}
    return fetch_json


def run_load(w, commit, **kw):
    home = w["tmp"] / "home"
    home.mkdir(exist_ok=True)
    answers = iter(kw.pop("answers", [commit[:8], "LOAD YES"]))
    return llm.load(commit, home=home, dry_run=kw.pop("dry_run", False), repo=w["repo"], live_root=w["live"], ask=lambda _p: next(answers), tty_required=False,
                    fetch_json=kw.pop("fetch_json", fetch(GREEN)), **kw)


# --- the manifest's own shape ---------------------------------------------------------------------------------------------

def test_validate_refuses_escaping_paths_and_unproven_worker_files():
    base = {"name": "x", "base_commit": "a" * 40, "betting_change": False, "overlays": {}}
    bad = dict(base, files=[{"path": "../etc/passwd", "new_sha256": "0" * 64, "live_sha256": "absent"},
                            {"path": "scripts/x.py", "new_sha256": "0" * 64, "live_sha256": "absent"},
                            {"path": "syndicate/w.py", "new_sha256": "0" * 64, "live_sha256": "absent", "worker_imported": True}])
    text = "\n".join(llm.validate(bad))
    assert "only plain relative paths" in text and text.count("only plain relative paths") == 2
    assert "needs worker_roles, worker_reason and worker_test" in text


# --- preflight ------------------------------------------------------------------------------------------------------------

def test_refuses_a_commit_not_on_main(world):
    commit, _ = make_bundle(world)
    sh(world["repo"], "git", "checkout", "-q", "-b", "side")
    world["write"]("x.txt", "x")
    sh(world["repo"], "git", "add", "-A")
    sh(world["repo"], "git", "commit", "-qm", "side")
    with pytest.raises(llm.LoadRefused, match="not on origin/main"):
        run_load(world, sh(world["repo"], "git", "rev-parse", "HEAD"))


@pytest.mark.parametrize("green,message", [({"load-tree"}, "no green full-baseline"), ({"full-baseline"}, "no green load-tree")])
def test_refuses_without_both_green_checks(world, green, message):
    commit, _ = make_bundle(world)
    with pytest.raises(llm.LoadRefused, match=message):
        run_load(world, commit, fetch_json=fetch(green))
    assert (world["live"] / "syndicate/blueprints/web_only.py").read_text() == "WEB = 1\n"


def test_pytest_baseline_counts_as_the_full_run(world):
    commit, _ = make_bundle(world)
    assert "loaded" in run_load(world, commit, fetch_json=fetch({"pytest-baseline", "load-tree"}))


# --- plan / hashes --------------------------------------------------------------------------------------------------------

def test_a_live_file_that_is_neither_expected_nor_new_prints_both_hashes_and_changes_nothing(world, capsys):
    commit, manifest = make_bundle(world)
    (world["live"] / "syndicate/blueprints/web_only.py").write_text("WEB = 99\n")
    with pytest.raises(llm.LoadRefused, match="nothing was changed"):
        run_load(world, commit, answers=[])
    out = capsys.readouterr().out
    entry = next(e for e in manifest["files"] if e["path"].endswith("web_only.py"))
    assert entry["live_sha256"] in out and entry["new_sha256"] in out and llm.sha256(b"WEB = 99\n") in out
    assert (world["live"] / "syndicate/data/index.npz").read_bytes() == bytes(range(256))  # not even the good files moved


# --- the load -------------------------------------------------------------------------------------------------------------

def test_load_copies_only_the_listed_files_byte_for_byte_including_binary(world):
    commit, _ = make_bundle(world)
    other = world["live"] / "syndicate/untouched.py"
    other.write_text("keep\n")
    calls = []
    out = run_load(world, commit, reload_web=lambda: calls.append("reload"), health=lambda: [])
    assert out.startswith("loaded 3 file(s)") and calls == ["reload"]
    assert (world["live"] / "syndicate/data/index.npz").read_bytes() == b"\x00\xff\x10new"
    assert (world["live"] / "syndicate/blueprints/web_only.py").read_text() == "WEB = 2\n" and other.read_text() == "keep\n"
    home = world["tmp"] / "home"
    assert any(home.glob("load_receipts/*.md")) and (home / ".deployed_commit_log").read_text().strip().endswith("bundle b1")


def test_python_needs_load_yes_and_the_first_8_characters(world):
    commit, _ = make_bundle(world)
    with pytest.raises(llm.LoadRefused, match="LOAD YES not given"):
        run_load(world, commit, answers=[commit[:8], "no"])
    with pytest.raises(llm.LoadRefused, match="confirmation did not match"):
        run_load(world, commit, answers=["deadbeef"])


def test_a_failed_health_check_restores_every_file_and_reloads_again(world):
    commit, _ = make_bundle(world)
    calls = []
    with pytest.raises(llm.LoadRefused, match="Everything was restored"):
        run_load(world, commit, reload_web=lambda: calls.append(1), health=lambda: ["/intelligence 500"])
    assert (world["live"] / "syndicate/blueprints/web_only.py").read_text() == "WEB = 1\n"
    assert (world["live"] / "syndicate/data/index.npz").read_bytes() == bytes(range(256)) and len(calls) == 2
    assert any((world["tmp"] / "home" / "load_receipts").glob("*ROLLED-BACK.md"))


def test_a_failure_halfway_through_copying_restores_the_files_already_copied(world, monkeypatch):
    commit, _ = make_bundle(world)
    real = Path.write_bytes
    seen = []

    def flaky(self, data):
        if self.name.endswith(".load-tmp"):
            seen.append(self.name)
            if len(seen) == 2:
                raise OSError("disk full")
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", flaky)
    with pytest.raises(llm.LoadRefused, match="Everything was restored"):
        run_load(world, commit, reload_web=lambda: None, health=lambda: [])
    monkeypatch.undo()
    for rel, original in (("syndicate/blueprints/web_only.py", b"WEB = 1\n"), ("syndicate/shared.py", b"used = 1\n"), ("syndicate/data/index.npz", bytes(range(256)))):
        assert (world["live"] / rel).read_bytes() == original
    assert not list(world["live"].rglob("*.load-tmp"))


def test_a_second_run_after_a_successful_load_is_a_no_op(world):
    commit, _ = make_bundle(world)
    run_load(world, commit, reload_web=lambda: None, health=lambda: [])
    calls = []
    out = run_load(world, commit, answers=[commit[:8]], reload_web=lambda: calls.append(1), health=lambda: [])
    assert out.startswith("loaded 0 file(s)") and calls == []


# --- worker files ---------------------------------------------------------------------------------------------------------

def test_a_manifest_that_hides_a_worker_import_is_refused(world):
    commit, manifest = make_bundle(world)
    # rewrite the bundle so shared.py claims worker_imported=false
    for entry in manifest["files"]:
        if entry["path"] == "syndicate/shared.py":
            entry["worker_imported"] = False
            entry.pop("worker_roles", None)
    world["write"](f"loads/b1/manifest.json", json.dumps(manifest))
    sh(world["repo"], "git", "add", "-A")
    sh(world["repo"], "git", "commit", "-qm", "edit")
    # the edited manifest must be re-added in a NEW bundle commit to count; simulate with a second name
    manifest["name"] = "b2"
    world["write"]("loads/b2/manifest.json", json.dumps(manifest))
    for entry in manifest["files"]:
        world["write"](f"loads/b2/files/{entry['path']}.bundle", llm.blob(world["repo"], commit, f"loads/b1/files/{entry['path']}.bundle"))
    sh(world["repo"], "git", "add", "-A")
    sh(world["repo"], "git", "commit", "-qm", "bundle b2")
    sh(world["repo"], "git", "push", "-q", "origin", "HEAD:main")
    with pytest.raises(llm.LoadRefused, match="nothing was changed"):
        run_load(world, sh(world["repo"], "git", "rev-parse", "HEAD"), answers=[])


def test_worker_closure_follows_function_level_and_package_imports(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "syndicate/features").mkdir(parents=True)
    (tmp_path / "scripts/run_refresh_worker.py").write_text("def go():\n    from syndicate.features import lazy\n")
    (tmp_path / "syndicate/__init__.py").write_text("")
    (tmp_path / "syndicate/features/__init__.py").write_text("")
    (tmp_path / "syndicate/features/lazy.py").write_text("from . import sibling\n")
    (tmp_path / "syndicate/features/sibling.py").write_text("")
    (tmp_path / "syndicate/features/web_only.py").write_text("")
    reached = llm.worker_closure(tmp_path)
    assert {"syndicate/features/lazy.py", "syndicate/features/sibling.py"} <= set(reached) and "syndicate/features/web_only.py" not in reached


# --- the tree the tests must run on ---------------------------------------------------------------------------------------

def test_assemble_is_base_plus_overlays_plus_the_listed_files_not_main(world, tmp_path):
    commit, manifest = make_bundle(world)
    world["write"]("syndicate/main_only.py", "from_main = 1\n")      # something main has that the live files do not
    sh(world["repo"], "git", "add", "-A")
    sh(world["repo"], "git", "commit", "-qm", "main moves on")
    dest = tmp_path / "tree"
    llm.assemble(world["repo"], commit, manifest, dest)
    assert not (dest / "syndicate/main_only.py").exists()
    assert (dest / "syndicate/blueprints/web_only.py").read_text() == "WEB = 2\n"
    assert (dest / "syndicate/data/index.npz").read_bytes() == b"\x00\xff\x10new" and (dest / "syndicate/page.py").read_text() == "VALUE = 1\n"


def test_a_run_that_is_not_finished_says_so_plainly(world):
    commit, _ = make_bundle(world)

    def fetch_json(path):
        if path.startswith("actions/runs?"):
            return {"workflow_runs": [{"id": 1}]}
        return {"jobs": [{"name": "full-baseline", "conclusion": "success"}, {"name": "load-tree", "conclusion": None, "status": "in_progress"}]}

    with pytest.raises(llm.LoadRefused, match="still running.*Wait for it to finish"):
        run_load(world, commit, fetch_json=fetch_json)


def test_the_assembled_tree_is_a_git_checkout_and_bundle_copies_do_not_look_like_code(world, tmp_path):
    commit, manifest = make_bundle(world)
    dest = tmp_path / "tree2"
    llm.assemble(world["repo"], commit, manifest, dest)
    assert sh(dest, "git", "log", "--format=%s") == "assembled tree" and sh(dest, "git", "status", "--porcelain") == ""
    assert not any(p.suffix == ".py" for p in (world["repo"] / "loads").rglob("*") if p.is_file())   # a repo-wide scan sees no extra .py


def test_a_later_bundle_loads_whether_or_not_the_earlier_one_is_live_and_refuses_any_other_state(world):
    repo, live, write = world["repo"], world["live"], world["write"]
    first_commit, first = make_bundle(world, name="b1")
    path = "syndicate/blueprints/web_only.py"
    new = b"WEB = 3\n"
    entry = {"path": path, "new_sha256": llm.sha256(new), "live_sha256": llm.sha256(llm.blob(repo, world["base"], path)),
             "worker_imported": False, "after_bundles": ["b1"]}
    second = {"name": "b2", "base_commit": world["base"], "overlays": {}, "betting_change": False, "files": [entry]}
    write("loads/b2/files/" + path + ".bundle", new)
    write("loads/b2/manifest.json", json.dumps(second))
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-qm", "bundle 2")
    commit = sh(repo, "git", "rev-parse", "HEAD")
    assert llm.validate(second) == []

    result = llm.plan(repo, commit, second, live)                       # earlier bundle NOT loaded: today's file is the base
    assert result["problems"] == [] and result["steps"][0]["state"] == "will_change"

    (live / path).write_bytes(b"WEB = 2\n")                              # earlier bundle loaded: its exact bytes
    result = llm.plan(repo, commit, second, live)
    assert result["problems"] == [] and result["steps"][0]["state"] == "will_change"

    (live / path).write_bytes(b"WEB = 99\n")                             # anything else is refused, and names both acceptable hashes
    result = llm.plan(repo, commit, second, live)
    assert result["steps"] == [] and "neither the expected live version nor the new one" in result["problems"][0]
    assert llm.sha256(b"WEB = 2\n") in result["problems"][0]


def test_a_measured_extra_live_version_is_accepted_and_any_other_is_still_refused(world):
    repo, live, write = world["repo"], world["live"], world["write"]
    path = "syndicate/blueprints/web_only.py"
    hand_patched = b"WEB = 1  # patched by hand on the machine\n"
    new = b"WEB = 3\n"
    entry = {"path": path, "new_sha256": llm.sha256(new), "live_sha256": llm.sha256(llm.blob(repo, world["base"], path)),
             "worker_imported": False, "also_live_sha256": [llm.sha256(hand_patched)]}
    manifest = {"name": "b3", "base_commit": world["base"], "overlays": {}, "betting_change": False, "files": [entry]}
    write("loads/b3/files/" + path + ".bundle", new)
    write("loads/b3/manifest.json", json.dumps(manifest))
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-qm", "bundle 3")
    commit = sh(repo, "git", "rev-parse", "HEAD")
    assert llm.validate(manifest) == []
    (live / path).write_bytes(hand_patched)
    result = llm.plan(repo, commit, manifest, live)
    assert result["problems"] == [] and result["steps"][0]["state"] == "will_change"
    (live / path).write_bytes(b"WEB = 99\n")
    assert "neither the expected live version" in llm.plan(repo, commit, manifest, live)["problems"][0]
    bad = {**manifest, "files": [{**entry, "also_live_sha256": ["nothex"]}]}
    assert any("also_live_sha256" in e for e in llm.validate(bad))


def test_page_check_sends_the_token_and_fails_a_redirect_to_sign_in(tmp_path, monkeypatch):
    """With the whole-site sign-in on, a redirect to /site/login ends in 200: it must not count as a good page."""
    env = tmp_path / "syndicate-prod"
    env.mkdir()
    (env / "local_production.env").write_text("OTHER=1\nADMIN_TOKEN='tok-xyz'\n")
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("SYNDICATE_ADMIN_TOKEN", raising=False)
    assert llm._admin_token(tmp_path) == "tok-xyz"
    sent = []

    class Resp:
        status = 200
        def __init__(self, url): self._url = url
        def geturl(self): return self._url
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout=0):
        sent.append(req.get_header("X-admin-token"))
        return Resp("http://x/site/login?next=/ask" if req.full_url.endswith("/ask") else req.full_url)

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    failures = llm.real_health(tmp_path, "http://x")()
    assert failures == ["/ask redirected to sign-in (no token?)"]
    assert set(sent) == {"tok-xyz"}
