"""Web Push for the blowout alerts: encryption (RFC 8291, cross-checked once against http_ece), VAPID signature, and that NOTHING is sent unless switched on."""
import json
import os
import struct

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from syndicate.features.scenario import webpush as WP
from syndicate.features.scenario import blowout_alerts as BA


def phone():
    k = ec.generate_private_key(ec.SECP256R1()); auth = os.urandom(16)
    pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return k, auth, {"endpoint": "https://push.example.test/abc", "keys": {"p256dh": WP.b64u(pub), "auth": WP.b64u(auth)}}


def decrypt(body, k, auth):
    """The receiving phone's side of RFC 8291, written out separately from encrypt()."""
    salt, (rs,), idlen = body[:16], struct.unpack(">I", body[16:20]), body[20]
    as_pub, ct = body[21:21 + idlen], body[21 + idlen:]
    ua_pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = k.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + ua_pub + as_pub).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    plain = AESGCM(cek).decrypt(nonce, ct, None)
    assert rs == 4096 and plain.endswith(b"\x02")
    return plain[:-1]


def test_encrypt_round_trips_and_is_not_plaintext():
    k, auth, sub = phone(); msg = json.dumps({"title": "Blowout under"}).encode()
    body = WP.encrypt(sub, msg)
    assert msg not in body and decrypt(body, k, auth) == msg


def test_vapid_header_is_a_valid_es256_token_for_the_endpoint_origin(tmp_path):
    pub = WP.make_keys(tmp_path, "mailto:someone@example.invalid")
    assert WP.make_keys(tmp_path) == pub                                  # a second call never replaces the key
    h = WP.vapid_authorization("https://push.example.test/abc", tmp_path, now=1000)
    tok = h.split("t=")[1].split(",")[0]; head, body, sig = tok.split(".")
    claims = json.loads(WP.unb64u(body))
    assert claims["aud"] == "https://push.example.test" and claims["sub"] == "mailto:someone@example.invalid" and claims["exp"] == 1000 + 12 * 3600
    r, s = int.from_bytes(WP.unb64u(sig)[:32], "big"), int.from_bytes(WP.unb64u(sig)[32:], "big")
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), WP.unb64u(pub)).verify(encode_dss_signature(r, s), f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    assert h.endswith("k=" + pub)
    assert oct(os.stat(tmp_path / "scenario" / WP.PRIVATE).st_mode & 0o777) == "0o600"


def test_nothing_is_sent_unless_switched_on_keyed_and_subscribed(tmp_path, monkeypatch):
    sent = []
    monkeypatch.setattr(WP, "SENDER", lambda url, headers, body: sent.append((url, headers, body)) or 201)
    k, auth, sub = phone()
    (tmp_path / "scenario").mkdir()
    assert WP.subscribe(tmp_path, sub) == {"ok": False, "why": "off"}                       # off: not even stored
    assert WP.broadcast(tmp_path, {"id": "1", "title": "t", "body": "b", "link": "/ask"})["skipped"] == "off"
    (tmp_path / "scenario" / WP.SWITCH).write_text(json.dumps({"on": True}))
    assert WP.broadcast(tmp_path, {"id": "1"})["skipped"] == "no phones subscribed"
    assert WP.subscribe(tmp_path, {"endpoint": "http://insecure.test/x", "keys": sub["keys"]})["why"] == "bad subscription"
    assert WP.subscribe(tmp_path, sub)["ok"]
    assert WP.broadcast(tmp_path, {"id": "1"})["skipped"] == "no VAPID key or contact subject"
    WP.make_keys(tmp_path)                                                                  # key but no contact yet
    assert WP.broadcast(tmp_path, {"id": "1"})["skipped"] == "no VAPID key or contact subject" and sent == []
    WP.make_keys(tmp_path, "mailto:someone@example.invalid")
    r = WP.broadcast(tmp_path, {"id": "1", "title": "Blowout under", "body": "Fanatics 170.5", "link": "/ask?game=1", "secret": "dropped"})
    assert r == {"sent": 1, "failed": 0, "dropped": 0, "skipped": None} and len(sent) == 1
    url, headers, body = sent[0]
    assert url == sub["endpoint"] and headers["Content-Encoding"] == "aes128gcm" and headers["Authorization"].startswith("vapid t=")
    assert json.loads(decrypt(body, k, auth)) == {"title": "Blowout under", "body": "Fanatics 170.5", "link": "/ask?game=1", "id": "1"}


def test_a_gone_phone_is_dropped_and_other_failures_kept(tmp_path, monkeypatch):
    (tmp_path / "scenario").mkdir(); (tmp_path / "scenario" / WP.SWITCH).write_text(json.dumps({"on": True})); WP.make_keys(tmp_path, "mailto:someone@example.invalid")
    a, b = phone()[2], phone()[2]; b["endpoint"] = "https://push.example.test/b"
    WP.subscribe(tmp_path, a); WP.subscribe(tmp_path, b)
    monkeypatch.setattr(WP, "SENDER", lambda url, headers, body: 410 if url.endswith("/abc") else 503)
    assert WP.broadcast(tmp_path, {"id": "1"}) == {"sent": 0, "failed": 1, "dropped": 1, "skipped": None}
    assert [s["endpoint"] for s in json.loads((tmp_path / "scenario" / WP.SUBS).read_text())] == ["https://push.example.test/b"]


def test_alert_fires_the_push_only_with_its_own_switch(tmp_path, monkeypatch):
    from test_blowout_alerts import _setup
    sent = []
    monkeypatch.setattr(WP, "SENDER", lambda url, headers, body: sent.append(url) or 201)
    now, _ = _setup(tmp_path, fan_line=170.5)                       # alerts on, push switch absent
    assert BA.update(tmp_path, now)["fired"] == 1 and sent == []
    ev = [json.loads(l)["event"] for l in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    assert ev == ["alert"]                                           # off is not even logged
    (tmp_path / "scenario" / "blowout_alerts_ncaab.json").unlink()
    (tmp_path / "scenario" / WP.SWITCH).write_text(json.dumps({"on": True})); WP.make_keys(tmp_path, "mailto:someone@example.invalid"); WP.subscribe(tmp_path, phone()[2])
    assert BA.update(tmp_path, now + 20)["fired"] == 1 and len(sent) == 1
    assert BA.current(tmp_path, now + 20)["push"]["key"] == WP.public_key(tmp_path)


def test_subscribe_route_checks_the_switch_and_the_shape(tmp_path, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    c = app.test_client(); sub = phone()[2]
    assert c.post("/api/ask/push/subscribe", json=sub).get_json() == {"ok": False, "why": "off"}
    (tmp_path / "scenario").mkdir(); (tmp_path / "scenario" / WP.SWITCH).write_text(json.dumps({"on": True}))
    assert c.post("/api/ask/push/subscribe", json={"endpoint": "x"}).get_json()["why"] == "bad subscription"
    assert c.post("/api/ask/push/subscribe", json=sub).get_json() == {"ok": True, "count": 1}


def test_status_says_why_push_is_not_set_up(tmp_path):
    assert WP.status(tmp_path)["state"] == "off" and not WP.status(tmp_path)["on"] and "not set up" in WP.status(tmp_path)["text"]
    (tmp_path / "scenario").mkdir(); (tmp_path / "scenario" / WP.SWITCH).write_text(json.dumps({"on": True}))
    assert WP.status(tmp_path)["state"] == "no_keys"
    WP.make_keys(tmp_path, "mailto:someone@example.invalid")
    assert WP.status(tmp_path)["state"] == "no_phone" and "no phone has signed up" in WP.status(tmp_path)["text"]
    WP.subscribe(tmp_path, phone()[2])
    s = WP.status(tmp_path)
    assert s["on"] and s["state"] == "ready" and "1 phone signed up" in s["text"]
    assert "someone@example" not in json.dumps(s)


def test_the_alerts_answer_carries_the_push_state_and_a_push_message_has_no_stake(tmp_path, monkeypatch):
    from test_blowout_alerts import _setup
    msgs = []
    monkeypatch.setattr(WP, "broadcast", lambda root, m: msgs.append(m) or {"sent": 1, "failed": 0, "dropped": 0, "skipped": None})
    now, _ = _setup(tmp_path, fan_line=170.5)
    assert BA.current(tmp_path, now)["push_state"]["state"] == "off"
    BA.update(tmp_path, now)
    assert len(msgs) == 1
    for bad in ("$", "stake", "balance", "bankroll", "account", "plan size"):
        assert bad not in json.dumps(msgs[0]).lower()


def test_a_new_sign_up_from_the_same_phone_replaces_the_older_one(tmp_path):
    import json
    from syndicate.features.scenario import webpush as W
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "push_alerts.json").write_text('{"on": true}')
    k = W.b64u(b"\x04" + b"a" * 64) if hasattr(W, "b64u") else None
    if k is None:
        import base64
        k = base64.urlsafe_b64encode(b"\x04" + b"a" * 64).decode().rstrip("=")
    import base64
    auth = base64.urlsafe_b64encode(b"b" * 16).decode().rstrip("=")
    sub = lambda n: {"endpoint": f"https://fcm.googleapis.com/fcm/send/{n}", "keys": {"p256dh": k, "auth": auth}}
    assert W.subscribe(tmp_path, sub("one"), "Android Chrome A")["count"] == 1
    assert W.subscribe(tmp_path, sub("two"), "Android Chrome A")["count"] == 1              # same phone: replaced
    assert W.subscribe(tmp_path, sub("three"), "Other phone")["count"] == 2                 # another phone stays
    assert W.subscribe(tmp_path, sub("four"))["count"] == 3                                  # no identity: nothing replaced
