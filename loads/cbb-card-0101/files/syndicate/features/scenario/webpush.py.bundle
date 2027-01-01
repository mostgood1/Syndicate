"""Web Push for the blowout-under alerts: the phone shows a notification even when Syndicate is closed. DEFAULT OFF and SILENT until told: nothing is sent to any push
server unless `<data root>/scenario/push_alerts.json` says {"on": true} AND a VAPID key pair and contact `subject` exist AND a phone has subscribed. Display only.

How it works: the page (alerts.js + sw.js) asks the phone's browser for a push subscription (an endpoint on the browser vendor's push service, plus two keys) and posts it to
/api/ask/push/subscribe; it is kept in `scenario/push_subscriptions.json`. When an alert fires, `broadcast` encrypts the alert for each subscription (RFC 8291, aes128gcm) and posts it
to that endpoint with a VAPID signature (RFC 8292). The push service (Google for Chrome and Android, Apple for iPhone, Mozilla for Firefox) only relays the encrypted bytes. No
pywebpush: this uses `cryptography`, already in requirements. iPhone only receives web push from a page added to the Home Screen (iOS 16.4+)."""
from __future__ import annotations

import base64
import json
import os
import struct
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

SWITCH = "push_alerts.json"
VAPID = "push_vapid.json"             # {"public": b64url uncompressed P-256 point, "subject": "mailto:..." or "https://..."}
PRIVATE = "push_vapid_private.pem"
SUBS = "push_subscriptions.json"
MAX_SUBS = 20
MAX_PAYLOAD = 3000                    # a push service accepts about 4 KB; keep well inside
SENDER = None                         # tests set this to a function (url, headers, body) -> status; None = the real HTTP post


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _dir(root) -> Path:
    return Path(root) / "scenario"


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def enabled(root) -> bool:
    f = _load(_dir(root) / SWITCH)
    return bool(isinstance(f, dict) and f.get("on"))


def public_key(root) -> str | None:
    v = _load(_dir(root) / VAPID)
    return v.get("public") if isinstance(v, dict) and v.get("public") else None


def make_keys(root, subject: str | None = None) -> str:
    """Create the VAPID key pair once (private key 0600 in the data root, public key in push_vapid.json). Returns the public key. Never overwrites an existing private key."""
    d = _dir(root); d.mkdir(parents=True, exist_ok=True)
    pem = d / PRIVATE
    if not pem.exists():
        k = ec.generate_private_key(ec.SECP256R1())
        pem.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        os.chmod(pem, 0o600)
    k = serialization.load_pem_private_key(pem.read_bytes(), None)
    pub = b64u(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    cur = _load(d / VAPID) or {}
    cur["public"] = pub
    if subject:
        cur["subject"] = subject
    (d / VAPID).write_text(json.dumps(cur), encoding="utf-8")
    return pub


def encrypt(sub: dict, payload: bytes, salt: bytes | None = None, as_key=None) -> bytes:
    """RFC 8291 aes128gcm body for one subscription {endpoint, keys: {p256dh, auth}}: header (salt, record size, key id = our public key) + one encrypted record."""
    ua_pub = unb64u(sub["keys"]["p256dh"]); auth = unb64u(sub["keys"]["auth"])
    as_key = as_key or ec.generate_private_key(ec.SECP256R1())
    as_pub = as_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = as_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    salt = salt or os.urandom(16)
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + ua_pub + as_pub).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    ct = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)          # one record: payload, then the 0x02 last-record delimiter
    return salt + struct.pack(">IB", 4096, len(as_pub)) + as_pub + ct


def vapid_authorization(endpoint: str, root, now: float | None = None) -> str | None:
    """`vapid t=<ES256 JWT for the endpoint's origin>, k=<our public key>` (RFC 8292), or None when the key or the contact subject is missing."""
    v = _load(_dir(root) / VAPID) or {}
    pem = _dir(root) / PRIVATE
    if not v.get("public") or not v.get("subject") or not pem.exists():
        return None
    u = urlparse(endpoint)
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": v["subject"]}, separators=(",", ":")).encode())
    key = serialization.load_pem_private_key(pem.read_bytes(), None)
    r, s = decode_dss_signature(key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig}, k={v['public']}"


def _post(url: str, headers: dict, body: bytes) -> int:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def valid_subscription(sub) -> bool:
    try:
        u = urlparse(sub["endpoint"])
        return u.scheme == "https" and bool(u.netloc) and len(unb64u(sub["keys"]["p256dh"])) == 65 and len(unb64u(sub["keys"]["auth"])) >= 16
    except Exception:  # noqa: BLE001
        return False


def subscribe(root, sub: dict, ua: str = "") -> dict:
    """Keep one phone's subscription (by endpoint). Only while push is switched on. Never returns the stored endpoints."""
    if not enabled(root):
        return {"ok": False, "why": "off"}
    if not valid_subscription(sub):
        return {"ok": False, "why": "bad subscription"}
    p = _dir(root) / SUBS
    subs = _load(p) or []
    import hashlib
    uah = hashlib.sha256(str(ua or "").encode("utf-8")).hexdigest()[:16] if ua else None
    host = urlparse(sub["endpoint"]).netloc
    # a new sign-up from the same phone (same browser identity, same push service) replaces the older one, so one alert is one message
    subs = [s for s in subs if s.get("endpoint") != sub["endpoint"] and not (uah and s.get("ua") == uah and urlparse(str(s.get("endpoint") or "")).netloc == host)]
    subs.append({"endpoint": sub["endpoint"], "keys": {"p256dh": sub["keys"]["p256dh"], "auth": sub["keys"]["auth"]}, "added": time.time(), **({"ua": uah} if uah else {})})
    subs = subs[-MAX_SUBS:]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(subs), encoding="utf-8")
    return {"ok": True, "count": len(subs)}


def status(root) -> dict:
    """Is phone push set up? {"on": bool, "text": plain words} for the alerts bar; reads three small files, counts only (no endpoint, key or contact leaves)."""
    if not enabled(root):
        return {"on": False, "state": "off", "text": "Phone alerts: not set up (the switch is off). Alerts show only on this page while it is open."}
    v = _load(_dir(root) / VAPID) or {}
    if not public_key(root) or not v.get("subject"):
        return {"on": False, "state": "no_keys", "text": "Phone alerts: not set up (no key or contact yet). Alerts show only on this page while it is open."}
    n = len(_load(_dir(root) / SUBS) or [])
    if not n:
        return {"on": False, "state": "no_phone", "text": "Phone alerts: switched on, but no phone has signed up yet. Open Syndicate on the phone and tap the sign-up button."}
    return {"on": True, "state": "ready", "text": f"Phone alerts: on, {n} phone{'s' if n != 1 else ''} signed up."}


def broadcast(root, message: dict) -> dict:
    """Send `message` ({title, body, link, id}) to every subscribed phone. Nothing leaves this machine unless push is switched on, keys and contact exist, and a phone subscribed.
    A subscription the push service says is gone (404 or 410) is dropped. Returns counts only."""
    out = {"sent": 0, "failed": 0, "dropped": 0, "skipped": None}
    if not enabled(root):
        out["skipped"] = "off"; return out
    p = _dir(root) / SUBS
    subs = _load(p) or []
    if not subs:
        out["skipped"] = "no phones subscribed"; return out
    payload = json.dumps({k: message.get(k) for k in ("title", "body", "link", "id")}, separators=(",", ":")).encode()[:MAX_PAYLOAD]
    keep = []
    for s in subs:
        auth = vapid_authorization(s["endpoint"], root)
        if not auth:
            out["skipped"] = "no VAPID key or contact subject"; return out
        try:
            status = (SENDER or _post)(s["endpoint"], {"Authorization": auth, "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "900", "Urgency": "high"}, encrypt(s, payload))
        except Exception:  # noqa: BLE001
            status = 0
        if status in (404, 410):
            out["dropped"] += 1; continue
        keep.append(s)
        out["sent" if 200 <= status < 300 else "failed"] += 1
    if len(keep) != len(subs):
        p.write_text(json.dumps(keep), encoding="utf-8")
    return out
