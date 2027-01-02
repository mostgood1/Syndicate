"""Whole-site sign-in for the PUBLIC web address. `[lane public-web-login, 2026-12-30]`

DEFAULT OFF. Nothing here runs unless `SYNDICATE_SITE_AUTH=required`. Off means the
site behaves exactly as before (the `/portfolio` gate in `portfolio_auth` and the
`/api/ops` token are untouched).

SWITCHED BY FILE OR ENV. The fleet builds env only at a full `down`/`up`, which kills
in-flight jobs and comes back LIVE. So every `SYNDICATE_SITE_*` setting may instead
live in `<data root>/site_auth/config.json` (a flat JSON object with the same key
names), read per request (cached 2 s). Env wins when both are set. Turning the gate
on or off is therefore a file write plus nothing else; the hooks are always installed
and cost one cached stat when off.

WHEN ON, EVERY REQUEST NEEDS A SESSION except `/healthz`, `/static/`, and the
sign-in pages. There are two roles:

  owner  full site. Credentials are `SYNDICATE_SITE_OWNER_USERNAME` +
         `SYNDICATE_SITE_OWNER_PASSWORD_HASH` (a werkzeug hash), falling back to the
         portfolio credentials so there is one password to keep.
  guest  an invited person. May use ONLY the paths in `GUEST_ALLOWED_GET_PREFIXES`
         (read-only boards and sheets). Everything else is refused on the server
         (403), not hidden in the page: portfolio, balances, bets, ops, the bet slip,
         every POST, and the Ask chat (it can log bets and reads live state).

CLOSED WHEN MISCONFIGURED. `required` with no owner credentials, a malformed hash,
or a too-short explicit secret answers 503 on every path but `/healthz`. It never
falls open.

SESSIONS carry no password. The cookie is an itsdangerous signature over
(username, session version, csrf token); the ROLE is looked up from the user store
on every request, so revoking a guest takes effect on their next click. HttpOnly,
SameSite=Lax, Secure whenever the request came in over https.

CSRF. Unsafe methods (POST/PUT/PATCH/DELETE) on a session need the browser to prove
the request is same-origin: `Sec-Fetch-Site: same-origin|none`, else an `Origin`
header whose host equals `Host`. A request with neither is refused. The site's own
forms (login, invites, logout) also carry a per-session token. A request that
authenticates with the ops token HEADER (scripts, not a browser) is not a CSRF
target and skips the origin check; the token in a query string is refused when the
request came through a proxy.

PASSWORD GUESSING. Failures are counted per client address (last `X-Forwarded-For`
hop, which is the one our own proxy appended), per username, and across everyone;
over the limit is 429 with `Retry-After`. Throttles are per gunicorn worker (two),
so the real ceiling is twice the number printed. scrypt itself costs ~50 ms a try.

INVITES are made and revoked by the owner at `/site/admin`. An invite is a link with
a one-time random token (only its sha256 is stored, 72 h expiry). The guest picks
their own username and password (12+ characters). Revoking deletes the user.
Users live in `<data root>/site_auth/users.json` (hashes only, mode 0600).
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from itsdangerous import URLSafeTimedSerializer

ENV_MODE = "SYNDICATE_SITE_AUTH"
COOKIE_NAME = "syndicate_site"
LOGIN_PATH = "/site/login"
LOGOUT_PATH = "/site/logout"
ADMIN_PATH = "/site/admin"
INVITE_PREFIX = "/site/invite/"
INVITE_TTL_SECONDS = 72 * 3600
MIN_PASSWORD_LEN = 12
MAX_FAILURES_PER_CLIENT = 8
MAX_FAILURES_PER_USER = 10
MAX_FAILURES_GLOBAL = 200
GUEST_REQUESTS_PER_MINUTE = 240
GUEST_ALL_REQUESTS_PER_MINUTE = 600   # across every guest together, per web process: guests must never slow the machine that bets
# GETs that DO something (start a worker run). A cross-site link must never reach them, even with a valid cookie.
# Page GETs (non-/api: every /api GET already refuses a cross-site request) that launch a run or queue a recompute.
# `tests/test_site_auth.py::test_every_get_that_queues_or_launches_is_protected` fails if a new one appears unlisted.
SIDE_EFFECT_GETS = frozenset({"/intelligence/run", "/intelligence", "/intelligence/status"})
FAILURE_WINDOW_SECONDS = 600
_SALT = "syndicate-site-auth-v1"
_USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")
_WERKZEUG_HASH = re.compile(r"(?:scrypt(?::\d+){0,3}|pbkdf2:[A-Za-z0-9_]+(?::\d+)?)\$[^$\s]+\$[0-9a-f]+")

# Reachable with no session at all.
OPEN_EXACT = frozenset({"/healthz", LOGIN_PATH, LOGOUT_PATH})
OPEN_PREFIXES = ("/static/", INVITE_PREFIX)

# A guest's whole world: read-only GETs. Anything not under one of these is 403 for a guest.
GUEST_ALLOWED_GET_PREFIXES = (
    "/mlb", "/nba", "/nhl", "/wnba", "/ncaab", "/ncaaf", "/nfl", "/soccer", "/wncaab",
    "/api/mlb/", "/api/nba/", "/api/nhl/", "/api/wnba/", "/api/ncaab/", "/api/ncaaf/", "/api/nfl/",
    "/api/soccer/", "/api/wncaab/",
    "/market-board", "/api/board/", "/api/home", "/syndicate",
    "/cheatsheets", "/api/cheatsheets",
    "/model-scorecard", "/api/model-scorecard", "/api/evaluation/",
    "/most-likely", "/api/most-likely", "/parlay-builder",
    "/rail-watch", "/api/rail-watch",
    "/intelligence/opportunity-board", "/intelligence/api/opportunity-board",
)
GUEST_ALLOWED_GET_EXACT = frozenset({"/", "/api/health"})

_lock = threading.Lock()
_failures: dict[str, list[float]] = {}
_users_cache: dict[str, Any] = {"mtime": None, "data": {"users": {}, "invites": {}}}
_reported: set[str] = set()


_file_cache: dict[str, Any] = {"key": None, "data": {}, "at": 0.0}


def _armed_path() -> Path:
    return _store_path().parent.parent.parent / ".site_auth_armed"


def _config_path() -> Path:
    return _store_path().with_name("config.json")


def _file_config() -> dict[str, Any]:
    now = time.monotonic()
    path = _config_path()
    with _lock:
        # keyed on the path: a different data root (another test, a moved disk) must never see the old answer
        if _file_cache["key"] == str(path) and now - _file_cache["at"] < 2.0:
            return _file_cache["data"]
    # A MISSING file is "off". A file that exists but cannot be read or parsed is NOT "off": it reads as
    # required-and-broken, so the site answers 503 instead of silently opening (review finding F9).
    broken = {"SYNDICATE_SITE_AUTH": "required", "_broken": "config_file_unreadable"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = broken
    except FileNotFoundError:
        # Missing is "off" -- unless the box was ARMED (`public_web.sh` writes a marker next to the data root, outside
        # `site_auth/`). Then a deleted file or directory, an unmounted disk or a restore that left it out answers 503.
        data = broken if _armed_path().exists() else {}
        if data:
            data = {**data, "_broken": "config_missing_but_armed"}
    except OSError:
        data = _file_cache["data"] if _file_cache["key"] == str(path) and _file_cache["data"] else broken
    except ValueError:
        data = broken
    with _lock:
        _file_cache.update(key=str(path), data=data, at=now)
    return data


def reset_config_cache() -> None:
    with _lock:
        _file_cache.update(key=None, data={}, at=0.0)


def _env(name: str) -> str:
    """Environment first, then `site_auth/config.json`. Stripped; empty when neither has it."""
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        raw = _file_config().get(name)
    return str(raw if raw is not None else "").strip()


def enabled() -> bool:
    return _env(ENV_MODE).lower() in {"required", "on", "1", "true", "yes"}


# ---------------------------------------------------------------- configuration


def owner_credentials() -> tuple[str, str]:
    """(username, werkzeug hash). Site keys first, then the portfolio's. Empty strings when unset."""
    user = _env("SYNDICATE_SITE_OWNER_USERNAME")
    pw_hash = _env("SYNDICATE_SITE_OWNER_PASSWORD_HASH")
    if user and pw_hash:
        return user, pw_hash
    try:
        from syndicate.features.shared import portfolio_auth as pa

        c = pa.credentials()
        if c.username and c.password_hash:
            return c.username, c.password_hash
    except Exception:  # noqa: BLE001
        pass
    return "", ""


def config_problem() -> str | None:
    """A named misconfiguration (never a value), or None when the gate can run."""
    user, pw_hash = owner_credentials()
    if not user or not pw_hash:
        return "owner_credentials_missing"
    if not _WERKZEUG_HASH.fullmatch(pw_hash):
        return "owner_password_hash_not_a_hash"
    if _file_config().get("_broken"):
        return str(_file_config()["_broken"])
    secret = _env("SYNDICATE_SITE_SESSION_SECRET")
    if secret and len(secret) < 32:
        return "session_secret_shorter_than_32"
    try:
        _signing_key()
    except Exception:  # noqa: BLE001
        return "session_secret_unavailable"
    return None


_secret_cache: dict[str, str] = {}


def _signing_key() -> str:
    """The explicit secret, else a random one kept in `site_auth/secret.key` (0600, made once, atomically).
    NEVER derived from the password hash: whoever can read the hash could then forge an owner cookie (review F3)."""
    secret = _env("SYNDICATE_SITE_SESSION_SECRET")
    if secret:
        return secret
    path = _store_path().with_name("secret.key")
    cached = _secret_cache.get(str(path))
    if cached:
        return cached
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    if not path.exists():
        tmp = path.with_name(f".secret.{os.getpid()}.{secrets.token_hex(4)}.tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(secrets.token_hex(32))
        try:
            os.link(tmp, path)  # atomic and exclusive: the other worker's copy wins or loses cleanly
        except FileExistsError:
            pass
        except OSError:  # a filesystem without hard links: fall back to an exclusive create
            try:
                fd2 = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd2, "w") as fh2:
                    fh2.write(tmp.read_text())
            except FileExistsError:
                pass
        finally:
            os.unlink(tmp)
    value = path.read_text(encoding="utf-8").strip()
    if len(value) < 32:
        raise RuntimeError("site secret too short")
    _secret_cache[str(path)] = value
    return value


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_signing_key(), salt=_SALT)


def _session_seconds(role: str) -> int:
    name = "SYNDICATE_SITE_OWNER_SESSION_DAYS" if role == "owner" else "SYNDICATE_SITE_GUEST_SESSION_DAYS"
    try:
        days = int(_env(name) or (14 if role == "owner" else 7))
    except ValueError:
        days = 14 if role == "owner" else 7
    return max(1, min(days, 90)) * 86400


def allowed_hosts() -> set[str]:
    return {h.strip().lower() for h in _env("SYNDICATE_SITE_ALLOWED_HOSTS").split(",") if h.strip()}


def _extra_guest_prefixes() -> tuple[str, ...]:
    return tuple(p.strip() for p in _env("SYNDICATE_SITE_GUEST_EXTRA_GET").split(",") if p.strip().startswith("/"))


# ---------------------------------------------------------------- user store


def _store_path() -> Path:
    try:
        from syndicate.features.shared.refresh_state_store import data_root

        root = Path(data_root())
    except Exception:  # noqa: BLE001
        root = Path((os.environ.get("SYNDICATE_DATA_ROOT") or "").strip() or "data")   # not _env(): that reads this very file
    return root / "site_auth" / "users.json"


def _read_store() -> dict[str, Any]:
    path = _store_path()
    try:
        st = path.stat()
    except OSError:
        return {"users": {}, "invites": {}}
    key = (str(path), st.st_mtime_ns, st.st_ino, st.st_size)
    with _lock:
        if _users_cache["mtime"] == key:
            return _users_cache["data"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (OSError, ValueError):
        # A failed read is NOT cached and is not "empty": keep serving the last good copy (or nothing).
        with _lock:
            return _users_cache["data"] if _users_cache["mtime"] else {"users": {}, "invites": {}}
    data.setdefault("users", {})
    data.setdefault("invites", {})
    with _lock:
        _users_cache["mtime"] = key
        _users_cache["data"] = data
    return data


def _read_store_strict() -> dict[str, Any]:
    """For writers: a missing file is an empty store, an unreadable or malformed one RAISES (never wipe guests)."""
    path = _store_path()
    if not path.exists():
        return {"users": {}, "invites": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("users.json is not an object")
    data.setdefault("users", {})
    data.setdefault("invites", {})
    return data


def _write_store(data: dict[str, Any]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".users.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)
    with _lock:
        _users_cache["mtime"] = None


def _mutate(fn: Any) -> Any:
    """Read-modify-write under a file lock, so the two gunicorn workers cannot lose an update."""
    import fcntl

    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name("users.lock"), "a+") as lockfh:
        fcntl.flock(lockfh, fcntl.LOCK_EX)
        try:
            with _lock:
                _users_cache["mtime"] = None
            data = _read_store_strict()
            result = fn(data)
            _write_store(data)
            return result
        finally:
            fcntl.flock(lockfh, fcntl.LOCK_UN)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invite(note: str = "", created_by: str = "owner", now: float | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time() if now is None else now

    def fn(data: dict[str, Any]) -> None:
        # Drop expired invites while here.
        data["invites"] = {k: v for k, v in data["invites"].items() if v.get("expires", 0) > now}
        data["invites"][_hash_token(token)] = {
            "role": "guest", "note": str(note)[:80], "created": now, "expires": now + INVITE_TTL_SECONDS,
            "created_by": created_by,
        }

    _mutate(fn)
    return token


def invite_valid(token: str, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    inv = _read_store()["invites"].get(_hash_token(str(token or "")))
    return bool(inv and inv.get("expires", 0) > now)


def accept_invite(token: str, username: str, password: str, now: float | None = None) -> str | None:
    """None on success, else a plain-English reason. The invite is consumed in the same write."""
    from werkzeug.security import generate_password_hash

    now = time.time() if now is None else now
    username = normalise_username(username)
    owner_name, _ = owner_credentials()
    if not _USERNAME_RE.fullmatch(username):
        return "Pick a username of 3 to 32 letters, digits, dots, dashes or underscores."
    if username == owner_name.lower():
        return "That username can't be used. Pick another."
    if len(password or "") < MIN_PASSWORD_LEN:
        return f"Use a password of at least {MIN_PASSWORD_LEN} characters."
    if password.lower() == username:
        return "The password cannot be the username."
    new_hash = generate_password_hash(password)

    def fn(data: dict[str, Any]) -> str | None:
        key = _hash_token(str(token or ""))
        inv = data["invites"].get(key)
        if not inv or inv.get("expires", 0) <= now:
            return "This invite has expired or was already used."
        if username in data["users"]:
            return "That username can't be used. Pick another."
        del data["invites"][key]
        data["users"][username] = {"role": inv.get("role", "guest"), "hash": new_hash, "created": now,
                                   "sv": secrets.token_hex(8), "note": inv.get("note", "")}
        return None

    return _mutate(fn)


def revoke_user(username: str) -> bool:
    def fn(data: dict[str, Any]) -> bool:
        return data["users"].pop(str(username), None) is not None

    return bool(_mutate(fn))


def revoke_invite(prefix: str) -> bool:
    def fn(data: dict[str, Any]) -> bool:
        hit = [k for k in data["invites"] if k.startswith(str(prefix)) and len(str(prefix)) >= 8]
        for k in hit:
            del data["invites"][k]
        return bool(hit)

    return bool(_mutate(fn))


# ---------------------------------------------------------------- identity


def _owner_fingerprint() -> str:
    _, pw_hash = owner_credentials()
    return hashlib.sha256(pw_hash.encode()).hexdigest()[:12]


def owner_session_version(create: bool = False) -> str | None:
    """`<random>.<hash fingerprint>`: a new owner password, or `bump_owner_sessions()`, ends every owner cookie (F2)."""
    sv = _read_store().get("owner_sv")
    if not sv and create:
        def fn(data: dict[str, Any]) -> str:
            data.setdefault("owner_sv", secrets.token_hex(8))
            return str(data["owner_sv"])

        sv = _mutate(fn)
    return f"{sv}.{_owner_fingerprint()}" if sv else None


def bump_owner_sessions() -> None:
    def fn(data: dict[str, Any]) -> None:
        data["owner_sv"] = secrets.token_hex(8)

    _mutate(fn)


def check_login(username: str, password: str) -> tuple[str, str, str] | None:
    """(username, role, session_version) when the credentials are right, else None. Both branches cost a hash."""
    from werkzeug.security import check_password_hash

    name = normalise_username(username)
    owner_name, owner_hash = owner_credentials()
    users = _read_store()["users"]
    rec = users.get(name)
    # Always run one hash check so a wrong username costs what a wrong password costs.
    if name and hmac.compare_digest(name.encode(), owner_name.strip().lower().encode()):
        ok = check_password_hash(owner_hash, str(password or ""))
        return (owner_name, "owner", owner_session_version(create=True) or "") if ok else None
    if rec:
        ok = check_password_hash(rec["hash"], str(password or ""))
        return (name, rec.get("role", "guest"), rec.get("sv", "")) if ok else None
    check_password_hash(owner_hash or "scrypt:32768:8:1$x$00", str(password or ""))
    return None


def normalise_username(value: Any) -> str:
    """ONE spelling of a username for the throttle and the check: `"Boss  "` and `"boss"` are the same person (F4)."""
    return str(value or "").strip().lower()[:64]


def issue_cookie_value(username: str, role: str, sv: str, csrf: str | None = None) -> str:
    return str(_serializer().dumps({"u": username, "r": role, "v": sv, "c": csrf or secrets.token_urlsafe(24)}))


def session_from_cookie(raw: Any) -> dict[str, str] | None:
    """{'user','role','csrf'} for a valid, unrevoked session, else None. The role comes from the store, not the cookie."""
    if not raw or config_problem():
        return None
    try:
        data, issued = _serializer().loads(str(raw), max_age=_session_seconds("owner"), return_timestamp=True)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict):
        return None
    user, role, sv, csrf = data.get("u"), data.get("r"), data.get("v"), data.get("c")
    if not (isinstance(user, str) and isinstance(csrf, str)):
        return None
    if role == "owner":
        owner_name, _ = owner_credentials()
        if user != owner_name or not sv or sv != owner_session_version():
            return None
        return {"user": user, "role": "owner", "csrf": csrf}
    rec = _read_store()["users"].get(user)
    if not rec or rec.get("sv") != sv or rec.get("role", "guest") != "guest":
        return None
    if time.time() - issued.timestamp() > _session_seconds("guest"):
        return None
    return {"user": user, "role": "guest", "csrf": csrf}


# ---------------------------------------------------------------- policy


def is_open_path(path: str) -> bool:
    return path in OPEN_EXACT or path.startswith(OPEN_PREFIXES)


def guest_may(method: str, path: str) -> bool:
    """The guest allowlist. Read-only GET/HEAD under an allowed prefix; nothing else."""
    if method not in {"GET", "HEAD"}:
        return False
    if path in GUEST_ALLOWED_GET_EXACT:
        return True
    for prefix in GUEST_ALLOWED_GET_PREFIXES + _extra_guest_prefixes():
        base = prefix.rstrip("/")
        # "/mlb" matches "/mlb" and "/mlb/...", never "/mlbx".
        if path == base or path.startswith(base + "/"):
            return True
    return False


def decide(role: str | None, method: str, path: str) -> str:
    """'allow', 'login' (no session), or 'deny' (signed in but not permitted). Pure; the audit and the tests call it."""
    method = method.upper()
    if is_open_path(path):
        return "allow"
    if role == "owner":
        return "allow"
    if role == "guest":
        return "allow" if guest_may(method, path) else "deny"
    return "login"


def _same_origin(request: Any) -> bool:
    site = str(request.headers.get("Sec-Fetch-Site") or "").lower()
    if site:
        return site in {"same-origin", "none"}
    origin = request.headers.get("Origin") or ""
    if not origin or origin == "null":
        return False
    try:
        netloc = urlsplit(origin).netloc.lower()
    except ValueError:
        return False
    # The Host a tunnel passes on, or a name we were told to answer to (survives a Host rewrite).
    return netloc == str(request.host or "").lower() or netloc in allowed_hosts()


def _cross_site_refusal(request: Any, path: str) -> str | None:
    """A reason to refuse, or None. Browsers send Sec-Fetch-*; a cookie rides cross-site GET navigations under
    SameSite=Lax, so GETs get a rule too (review F1)."""
    site = str(request.headers.get("Sec-Fetch-Site") or "").lower()
    if request.method in {"GET", "HEAD"}:
        if path in SIDE_EFFECT_GETS and site not in {"same-origin", "none"}:
            return "That action must be started from the site itself."
        if site in {"cross-site", "same-site"} and not (
            str(request.headers.get("Sec-Fetch-Mode") or "").lower() == "navigate" and not path.startswith("/api/")
        ):
            return "Cross-site request refused."
        return None
    if request.method == "OPTIONS":
        return None
    return None if _same_origin(request) else "Cross-site request refused."


_guest_hits: dict[str, list[float]] = {}


def _guest_rate_limited(user: str) -> bool:
    now = time.time()
    with _lock:
        hits = [t for t in _guest_hits.get(user, []) if now - t < 60]
        hits.append(now)
        _guest_hits[user] = hits
        total = [t for t in _guest_hits.get("\0all", []) if now - t < 60]
        total.append(now)
        _guest_hits["\0all"] = total
        return len(hits) > GUEST_REQUESTS_PER_MINUTE or len(total) > GUEST_ALL_REQUESTS_PER_MINUTE


def client_key(request: Any) -> str:
    cf = str(request.headers.get("CF-Connecting-IP") or "").strip()
    # Cloudflare overwrites this header; Tailscale Funnel and anything else would pass a client's own value through.
    if cf and _env("SYNDICATE_SITE_TRUST_CF").lower() in {"1", "true", "yes", "on"}:
        return cf
    forwarded = [p.strip() for p in str(request.headers.get("X-Forwarded-For") or "").split(",") if p.strip()]
    return forwarded[-1] if forwarded else str(getattr(request, "remote_addr", None) or "unknown")


def _recent(key: str, now: float) -> list[float]:
    kept = [t for t in _failures.get(key, []) if now - t < FAILURE_WINDOW_SECONDS]
    if kept:
        _failures[key] = kept
    else:
        _failures.pop(key, None)
    return kept


_unlock_seen: dict[str, float] = {"at": 0.0}


def _apply_unlock_file() -> None:
    """`public_web.sh unlock` touches `site_auth/unlock`: clears every counter (a stranger can otherwise lock the owner out
    for ten minutes by failing on purpose; this is the way back in)."""
    try:
        at = _store_path().with_name("unlock").stat().st_mtime
    except OSError:
        return
    with _lock:
        if at > _unlock_seen["at"]:
            _unlock_seen["at"] = at
            _failures.clear()


DEVICE_MAX_FAILURES = 20


def throttled(client: str, username: str = "", now: float | None = None, device: str | None = None) -> bool:
    """Too many failures? The per-address limit always applies. The per-username and everyone-together limits exist to
    stop guessing from many addresses, and they apply only to a device that has NOT signed in as this user before:
    a stranger failing on purpose cannot lock out the person's own phone or laptop."""
    now = time.time() if now is None else now
    _apply_unlock_file()
    with _lock:
        if device:
            # A device that has signed in as this user before: its own budget, not the shared address or username ones,
            # so a stranger (or an address everyone shares) cannot lock it out, and a stolen cookie still gets only 20 tries.
            return len(_recent("d:" + device, now)) >= DEVICE_MAX_FAILURES
        if len(_recent("c:" + client, now)) >= MAX_FAILURES_PER_CLIENT:
            return True
        return (
            (bool(username) and len(_recent("u:" + normalise_username(username), now)) >= MAX_FAILURES_PER_USER)
            or len(_recent("*", now)) >= MAX_FAILURES_GLOBAL
        )


def note_failure(client: str, username: str = "", now: float | None = None, device: str | None = None) -> None:
    now = time.time() if now is None else now
    with _lock:
        extra = ("d:" + device,) if device else ()
        for key in ("c:" + client, "*") + extra + (("u:" + normalise_username(username),) if username else ()):
            _failures.setdefault(key, []).append(now)
        if len(_failures) > 10_000:
            for stale in [k for k in list(_failures) if k != "*"]:
                _recent(stale, now)


def reset_throttle() -> None:
    with _lock:
        _failures.clear()
        _guest_hits.clear()
        _unlock_seen["at"] = 0.0
        _secret_cache.clear()


# ---------------------------------------------------------------- pages


def _page(title: str, body: str, status: int = 200) -> Any:
    from flask import Response

    doc = (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font:16px system-ui,sans-serif;max-width:420px;margin:12vh auto;padding:0 16px;color:#1b1f24}"
        "input,button{font:inherit;padding:10px;width:100%;box-sizing:border-box;margin:6px 0}"
        "button{background:#14532d;color:#fff;border:0;border-radius:6px;cursor:pointer}"
        ".err{color:#b42318}table{width:100%;border-collapse:collapse;font-size:14px}"
        "td,th{padding:6px;border-bottom:1px solid #ddd;text-align:left}code{word-break:break-all}"
        "form.inline{display:inline}form.inline button{width:auto;padding:4px 10px;background:#7a1f1f}</style></head>"
        f"<body><h1 style=\"font-size:22px\">{html.escape(title)}</h1>{body}</body></html>"
    )
    return Response(doc, status=status, mimetype="text/html", headers={"Cache-Control": "private, no-store"})


def _csrf_field(token: str) -> str:
    return f"<input type=\"hidden\" name=\"csrf\" value=\"{html.escape(token)}\">"


def _login_form(next_target: str, error: str | None, csrf: str, username: str = "") -> str:
    err = f"<p class=\"err\">{html.escape(error)}</p>" if error else ""
    return (
        f"{err}<form method=\"post\" action=\"{LOGIN_PATH}\" autocomplete=\"on\">{_csrf_field(csrf)}"
        f"<input type=\"hidden\" name=\"next\" value=\"{html.escape(next_target)}\">"
        f"<input name=\"username\" placeholder=\"Username\" autocomplete=\"username\" value=\"{html.escape(username)}\" required>"
        "<input name=\"password\" type=\"password\" placeholder=\"Password\" autocomplete=\"current-password\" required>"
        "<button>Sign in</button></form>"
    )


def safe_next(value: Any) -> str:
    target = str(value or "").strip()
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or parts.path.startswith("/site/") or parts.path.startswith("/api/"):
        return "/"
    return target


def _pre_login_csrf(request: Any) -> str:
    """A signed, short-lived token for the logged-out forms (login, invite accept)."""
    return str(URLSafeTimedSerializer(_signing_key(), salt=_SALT + "-form").dumps({"n": secrets.token_hex(8)}))


def _pre_login_csrf_ok(token: Any) -> bool:
    try:
        URLSafeTimedSerializer(_signing_key(), salt=_SALT + "-form").loads(str(token or ""), max_age=3600)
        return True
    except Exception:  # noqa: BLE001
        return False


DEVICE_COOKIE = "syndicate_dev"
_DEVICE_SALT = _SALT + "-device"


def _device_version(username: str) -> str | None:
    """What a device cookie must still match: the owner session version (new password or sign-out-everywhere ends it),
    or the guest's own session version (removing the guest ends it)."""
    name = normalise_username(username)
    if name == owner_credentials()[0].strip().lower():
        return owner_session_version()
    rec = _read_store()["users"].get(name)
    return rec.get("sv") if rec else None


def known_device(request: Any, username: str) -> str | None:
    """The device id when this browser has signed in as `username` before and the cookie is still current, else None."""
    raw = request.cookies.get(DEVICE_COOKIE)
    if not raw or config_problem():
        return None
    try:
        data = URLSafeTimedSerializer(_signing_key(), salt=_DEVICE_SALT).loads(str(raw), max_age=400 * 86400)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(data, dict) or data.get("u") != normalise_username(username):
        return None
    current = _device_version(username)
    if not current or data.get("s") != current or not isinstance(data.get("n"), str):
        return None
    return data["n"]


def _remember_device(response: Any, request: Any, username: str) -> None:
    value = URLSafeTimedSerializer(_signing_key(), salt=_DEVICE_SALT).dumps(
        {"u": normalise_username(username), "n": secrets.token_hex(8), "s": _device_version(username) or ""})
    public = _env("SYNDICATE_SITE_PUBLIC_URL")
    public_host = urlsplit(public).netloc.lower() if public.startswith("https://") else ""
    secure = (request.is_secure or str(request.headers.get("X-Forwarded-Proto") or "").lower() == "https"
              or (bool(public_host) and str(request.host or "").lower() == public_host))
    response.set_cookie(DEVICE_COOKIE, value, max_age=400 * 86400, httponly=True, samesite="Lax", secure=secure, path="/")


def _set_cookie(response: Any, request: Any, value: str, role: str) -> None:
    public = _env("SYNDICATE_SITE_PUBLIC_URL")
    public_host = urlsplit(public).netloc.lower() if public.startswith("https://") else ""
    secure = (request.is_secure or str(request.headers.get("X-Forwarded-Proto") or "").lower() == "https"
              or (bool(public_host) and str(request.host or "").lower() == public_host))
    response.set_cookie(COOKIE_NAME, value, max_age=_session_seconds(role), httponly=True, samesite="Lax",
                        secure=secure, path="/")


# ---------------------------------------------------------------- install


def install_site_auth(app: Any) -> None:
    """Register the gate FIRST in the app's before_request list, plus the sign-in and admin routes.
    The hooks are always installed; each one returns at once unless `enabled()`."""
    from flask import g, jsonify, make_response, redirect, request

    print(f"[site_auth] SITE_AUTH_MODE enabled={enabled()} problem={(config_problem() or 'none') if enabled() else 'n/a'}",
          flush=True)

    def session() -> dict[str, str] | None:
        if not hasattr(g, "_site_session"):
            g._site_session = session_from_cookie(request.cookies.get(COOKIE_NAME))
        return g._site_session

    def refuse(status: int, message: str) -> Any:
        if request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json":
            response = jsonify({"ok": False, "error": message})
            response.status_code = status
            return response
        return _page("Not available", f"<p>{html.escape(message)}</p>", status)

    def gate() -> Any:
        if not enabled():
            return None
        path = request.path
        hosts = allowed_hosts()
        if hosts and str(request.host or "").split(":")[0].lower() not in hosts:
            return refuse(421, "Unknown host.")
        problem = config_problem()
        if problem:
            if "misconfig" not in _reported:
                _reported.add("misconfig")
                print(f"[site_auth] SITE_AUTH_MISCONFIGURED problem={problem} -- 503 on every path but /healthz", flush=True)
            if path == "/healthz":
                return None
            return refuse(503, "Sign-in is not configured on this server.")
        if path == "/healthz":
            return None
        # A script holding the ops token HEADER is the owner. It is not a browser, so there is nothing to forge cross-site.
        token_header = request.headers.get("X-Admin-Token")
        if token_header:
            from syndicate.features.shared import portfolio_auth as pa

            if pa.request_has_admin_token(request, app.config):
                g.site_role = "owner"
                g.site_token_auth = True
                return None
        # Every unsafe request proves same-origin, the sign-in and invite forms included (review F5).
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            why = _cross_site_refusal(request, path)
            if why:
                return refuse(403, why)
        if is_open_path(path):
            return None
        if request.args.get("admin_token") and (request.headers.get("X-Forwarded-For") or request.headers.get("CF-Connecting-IP")):
            return refuse(400, "Send the token in the X-Admin-Token header.")
        sess = session()
        role = sess["role"] if sess else None
        g.site_role = role
        verdict = decide(role, request.method, path)
        if verdict == "login":
            if request.method in {"GET", "HEAD"} and not path.startswith("/api/"):
                target = request.full_path[:-1] if request.full_path.endswith("?") else request.full_path
                return redirect(f"{LOGIN_PATH}?next={quote(target, safe='/')}", code=302)
            return refuse(401, "Sign in required.")
        if verdict == "deny":
            return refuse(403, "Your account cannot open this.")
        why = _cross_site_refusal(request, path) if request.method in {"GET", "HEAD"} else None
        if why:
            return refuse(403, why)
        if role == "guest" and _guest_rate_limited(sess["user"] if sess else ""):
            r = refuse(429, "Slow down a little.")
            r.headers["Retry-After"] = "30"
            return r
        return None

    app.before_request_funcs.setdefault(None, []).insert(0, gate)

    @app.after_request
    def _headers(response: Any) -> Any:
        if not enabled():
            return response
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("X-Frame-Options", "SAMEORIGIN")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.is_secure or str(request.headers.get("X-Forwarded-Proto") or "").lower() == "https":
            h.setdefault("Strict-Transport-Security", "max-age=15552000")
        if not request.path.startswith("/static/"):
            # A shared cache between us and the browser must never keep a signed-in page.
            if "Cache-Control" not in h or "public" in h.get("Cache-Control", ""):
                h["Cache-Control"] = "private, no-store"
        return response

    def login_view() -> Any:
        if not enabled():
            return _page("Not found", "<p>Not found.</p>", 404)
        next_target = safe_next(request.values.get("next"))
        sess = session()
        if request.method == "GET":
            if sess:
                return redirect(next_target, code=302)
            return _page("Sign in to Syndicate", _login_form(next_target, None, _pre_login_csrf(request)))
        if not _pre_login_csrf_ok(request.form.get("csrf")):
            return _page("Sign in to Syndicate", _login_form(next_target, "The form expired. Try again.", _pre_login_csrf(request)), 400)
        client = client_key(request)
        name = normalise_username(request.form.get("username"))
        device = known_device(request, name)
        if throttled(client, name, device=device):
            print("[site_auth] LOGIN_THROTTLED", flush=True)
            r = make_response(_page("Sign in to Syndicate", _login_form(next_target, "Too many attempts. Wait ten minutes.", _pre_login_csrf(request)), 429))
            r.headers["Retry-After"] = str(FAILURE_WINDOW_SECONDS)
            return r
        found = check_login(name, str(request.form.get("password") or ""))
        if not found:
            note_failure(client, name, device=device)
            print("[site_auth] LOGIN_FAILED", flush=True)  # never the attempted name
            return _page("Sign in to Syndicate", _login_form(next_target, "That username and password don't match.", _pre_login_csrf(request), name), 401)
        user, role, sv = found
        print(f"[site_auth] LOGIN_OK role={role}", flush=True)
        response = redirect(next_target if role == "owner" or guest_may("GET", urlsplit(next_target).path) else "/", code=303)
        _set_cookie(response, request, issue_cookie_value(user, role, sv), role)
        _remember_device(response, request, name)
        return response

    def logout_view() -> Any:
        if not enabled():
            return _page("Not found", "<p>Not found.</p>", 404)
        sess = session()
        if not sess or not hmac.compare_digest(str(request.form.get("csrf") or ""), sess["csrf"]):
            return redirect(LOGIN_PATH, code=303)
        response = redirect(LOGIN_PATH, code=303)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    def invite_view(token: str) -> Any:
        if not enabled():
            return _page("Not found", "<p>Not found.</p>", 404)
        if not invite_valid(token):
            return _page("Invite", "<p>This invite has expired or was already used. Ask for a new one.</p>", 404)
        form = lambda err, name="": (  # noqa: E731
            (f"<p class=\"err\">{html.escape(err)}</p>" if err else "")
            + f"<p>Pick a username and a password of {MIN_PASSWORD_LEN}+ characters.</p>"
            f"<form method=\"post\">{_csrf_field(_pre_login_csrf(request))}"
            f"<input name=\"username\" placeholder=\"Username\" autocomplete=\"username\" value=\"{html.escape(name)}\" required>"
            "<input name=\"password\" type=\"password\" placeholder=\"Password\" autocomplete=\"new-password\" required>"
            "<button>Create my login</button></form>")
        if request.method == "GET":
            return _page("Welcome to Syndicate", form(""))
        if not _pre_login_csrf_ok(request.form.get("csrf")):
            return _page("Welcome to Syndicate", form("The form expired. Try again."), 400)
        client = client_key(request)
        if throttled(client):
            return _page("Welcome to Syndicate", form("Too many attempts. Wait ten minutes."), 429)
        name = str(request.form.get("username") or "")
        err = accept_invite(token, name, str(request.form.get("password") or ""))
        if err:
            note_failure(client)
            return _page("Welcome to Syndicate", form(err, name), 400)
        found = check_login(name, str(request.form.get("password") or ""))
        response = redirect("/", code=303)
        if found:
            _set_cookie(response, request, issue_cookie_value(*found), found[1])
            _remember_device(response, request, name)
        print("[site_auth] INVITE_ACCEPTED", flush=True)
        return response

    def admin_view() -> Any:
        if not enabled():
            return _page("Not found", "<p>Not found.</p>", 404)
        sess = session()
        if not sess or sess["role"] != "owner":
            return refuse(403, "Owner only.")
        link = ""
        if request.method == "POST":
            if not hmac.compare_digest(str(request.form.get("csrf") or ""), sess["csrf"]):
                return refuse(403, "Form token mismatch.")
            action = request.form.get("action")
            if action == "invite":
                tok = create_invite(request.form.get("note") or "", sess["user"])
                base = _env("SYNDICATE_SITE_PUBLIC_URL").rstrip("/") or request.host_url.rstrip("/")
                link = f"<p>One-time link (shown once, valid 72 hours):</p><p><code>{html.escape(base + INVITE_PREFIX + tok)}</code></p>"
            elif action == "revoke_user":
                revoke_user(request.form.get("username") or "")
            elif action == "logout_all":
                bump_owner_sessions()
                response = redirect(LOGIN_PATH, code=303)
                response.delete_cookie(COOKIE_NAME, path="/")
                return response
            elif action == "revoke_invite":
                revoke_invite(request.form.get("id") or "")
        data = _read_store()
        now = time.time()
        csrf = _csrf_field(sess["csrf"])
        users = "".join(
            f"<tr><td>{html.escape(u)}</td><td>{html.escape(r.get('note', ''))}</td><td><form class=\"inline\" method=\"post\">{csrf}"
            f"<input type=\"hidden\" name=\"action\" value=\"revoke_user\"><input type=\"hidden\" name=\"username\" value=\"{html.escape(u)}\">"
            "<button>Remove</button></form></td></tr>" for u, r in sorted(data["users"].items()))
        invites = "".join(
            f"<tr><td>{html.escape(v.get('note', '') or k[:8])}</td><td>{max(0, int((v['expires'] - now) / 3600))} h left</td><td>"
            f"<form class=\"inline\" method=\"post\">{csrf}<input type=\"hidden\" name=\"action\" value=\"revoke_invite\">"
            f"<input type=\"hidden\" name=\"id\" value=\"{k[:16]}\"><button>Cancel</button></form></td></tr>"
            for k, v in sorted(data["invites"].items()) if v.get("expires", 0) > now)
        body = (
            f"{link}<form method=\"post\">{csrf}<input type=\"hidden\" name=\"action\" value=\"invite\">"
            "<input name=\"note\" placeholder=\"Who is this for? (just a label)\" maxlength=\"80\"><button>Create invite link</button></form>"
            f"<h2 style=\"font-size:17px\">Guests</h2><table>{users or '<tr><td>None yet</td></tr>'}</table>"
            f"<h2 style=\"font-size:17px\">Open invites</h2><table>{invites or '<tr><td>None</td></tr>'}</table>"
            f"<form method=\"post\" action=\"{LOGOUT_PATH}\">{csrf}<button style=\"margin-top:24px\">Sign out</button></form>"
            f"<form method=\"post\">{csrf}<input type=\"hidden\" name=\"action\" value=\"logout_all\"><button>Sign out of every device</button></form>")
        return _page("Guests and invites", body)

    app.add_url_rule(LOGIN_PATH, "site_auth_login", login_view, methods=["GET", "POST"])
    app.add_url_rule(LOGOUT_PATH, "site_auth_logout", logout_view, methods=["POST"])
    app.add_url_rule(INVITE_PREFIX + "<token>", "site_auth_invite", invite_view, methods=["GET", "POST"])
    app.add_url_rule(ADMIN_PATH, "site_auth_admin", admin_view, methods=["GET", "POST"])


__all__ = ["install_site_auth", "decide", "enabled", "config_problem", "guest_may", "create_invite",
           "accept_invite", "revoke_user", "check_login"]
