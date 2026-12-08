"""Streamed venue quotes: framing, parsers, subscription choice, overlay, switches."""

from __future__ import annotations

import json
import struct
import threading

import pytest

from syndicate.features.shared import venue_ws_quotes as vw

NOW = 1_800_000_000.0


# --- framing ---------------------------------------------------------------


class _FakeSock:
    def __init__(self, incoming: bytes):
        self.incoming = incoming
        self.sent = b""

    def recv(self, n):
        chunk, self.incoming = self.incoming[:n], self.incoming[n:]
        return chunk

    def sendall(self, data):
        self.sent += data

    def close(self):
        pass


def _server_frame(opcode: int, payload: bytes, fin: bool = True) -> bytes:
    head = bytes([(0x80 if fin else 0) | opcode])
    n = len(payload)
    if n < 126:
        head += bytes([n])
    elif n < 1 << 16:
        head += bytes([126]) + struct.pack("!H", n)
    else:
        head += bytes([127]) + struct.pack("!Q", n)
    return head + payload


def _unmask(frame: bytes) -> tuple[int, bytes]:
    opcode, n = frame[0] & 0x0F, frame[1] & 0x7F
    i = 2
    if n == 126:
        (n,) = struct.unpack("!H", frame[2:4])
        i = 4
    elif n == 127:
        (n,) = struct.unpack("!Q", frame[2:10])
        i = 10
    mask, body = frame[i:i + 4], frame[i + 4:i + 4 + n]
    return opcode, bytes(b ^ mask[j % 4] for j, b in enumerate(body))


def test_client_frames_are_masked_and_round_trip_every_length():
    for size in (0, 5, 125, 126, 70_000):
        payload = bytes(range(256)) * (size // 256) + bytes(range(size % 256))
        frame = vw.encode_frame(vw.OP_TEXT, payload)
        assert frame[1] & 0x80, "client frames must set the mask bit"
        assert _unmask(frame) == (vw.OP_TEXT, payload)


def test_recv_answers_ping_assembles_fragments_and_raises_on_close():
    stream = (
        _server_frame(vw.OP_PING, b"hi")
        + _server_frame(vw.OP_TEXT, b'{"a":', fin=False)
        + _server_frame(vw.OP_CONT, b"1}")
        + _server_frame(vw.OP_CLOSE, struct.pack("!H", 1008))
    )
    sock = _FakeSock(stream)
    ws = vw._WebSocket(sock)
    assert ws.recv() == '{"a":1}'
    assert _unmask(sock.sent) == (vw.OP_PONG, b"hi")
    with pytest.raises(vw.WebSocketClosed, match="close_1008"):
        ws.recv()


def test_accept_key_matches_rfc_example():
    assert vw.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


# --- parsers -----------------------------------------------------------------


def test_kalshi_ticker_message_reads_dollar_strings():
    raw = json.dumps({"type": "ticker", "sid": 1, "msg": {
        "market_ticker": "KXNBAGAME-X", "yes_bid_dollars": "0.4400", "yes_ask_dollars": "0.4600",
        "ts_ms": 1_800_000_000_500}})
    assert vw.parse_kalshi_message(raw) == ("KXNBAGAME-X", 0.44, 0.46, 1_800_000_000.5)
    assert vw.parse_kalshi_message('{"type":"subscribed","msg":{}}') is None
    assert vw.parse_kalshi_message("not json") is None


def test_polymarket_lite_and_full_messages():
    lite = json.dumps({"marketDataLite": {"marketSlug": "aec-nba-bos-nyk-2026-12-06",
                                          "bestBid": {"value": "0.55", "currency": "USD"},
                                          "bestAsk": {"value": "0.57", "currency": "USD"}}})
    assert vw.parse_polymarket_us_message(lite) == ("aec-nba-bos-nyk-2026-12-06", 0.55, 0.57, None)
    full = json.dumps({"marketData": {"marketSlug": "s", "bids": [{"px": {"value": "0.30"}, "qty": "1"}],
                                      "offers": [{"px": {"value": "0.33"}, "qty": "2"}]}})
    assert vw.parse_polymarket_us_message(full) == ("s", 0.30, 0.33, None)
    assert vw.parse_polymarket_us_message('{"heartbeat":{}}') is None


# --- what to subscribe --------------------------------------------------------


def _iso(t):
    from datetime import datetime, timezone

    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def test_kalshi_in_play_tickers_keep_open_markets_closing_soon():
    markets = [
        {"ticker": "LATE", "status": "active", "close_time": _iso(NOW + 7200)},
        {"ticker": "SOON", "status": "active", "close_time": _iso(NOW + 600)},
        {"ticker": "TOMORROW", "status": "active", "close_time": _iso(NOW + 86400)},
        {"ticker": "CLOSED", "status": "active", "close_time": _iso(NOW - 60)},
        {"ticker": "SETTLED", "status": "settled", "close_time": _iso(NOW + 600)},
    ]
    assert vw.kalshi_in_play_tickers(markets, now=NOW) == ["SOON", "LATE"]


def test_polymarket_in_play_slugs_use_game_start_and_league_window():
    rows = [
        {"slug": "aec-nba-a-b-2026-12-06", "gameStartTime": _iso(NOW - 3600)},
        {"slug": "aec-nba-c-d-2026-12-06", "gameStartTime": _iso(NOW + 7200)},  # not started
        {"slug": "aec-epl-e-f-2026-12-06", "gameStartTime": _iso(NOW - 3 * 3600)},  # soccer over
        {"slug": "aec-nba-g-h-2026-12-06", "gameStartTime": _iso(NOW - 60), "orderable": False},
    ]
    assert vw.polymarket_in_play_slugs(rows, now=NOW) == ["aec-nba-a-b-2026-12-06"]


# --- stream loop ----------------------------------------------------------------


class _ScriptedWS:
    def __init__(self, messages, stop):
        self.messages, self.stop, self.sent = list(messages), stop, []

    def send_json(self, obj):
        self.sent.append(obj)

    def recv(self):
        if self.messages:
            return self.messages.pop(0)
        self.stop.set()
        return None

    def close(self):
        pass


def test_kalshi_stream_subscribes_and_books_quotes(monkeypatch):
    stop = threading.Event()
    book = vw.QuoteBook(clock=lambda: NOW)
    msg = json.dumps({"type": "ticker", "msg": {"market_ticker": "T1", "yes_bid_dollars": "0.40",
                                                "yes_ask_dollars": "0.42"}})
    ws = _ScriptedWS([msg], stop)
    stream = vw.KalshiStream(book, stop, lambda: ["T1", "T2"], connect=lambda url, headers: ws,
                             clock=lambda: NOW)
    monkeypatch.setattr(stream, "headers", lambda: {"KALSHI-ACCESS-KEY": "k"})
    stream.run()
    assert ws.sent == [{"id": 1, "cmd": "subscribe",
                        "params": {"channels": ["ticker"], "market_tickers": ["T1", "T2"]}}]
    snap = book.snapshot()
    assert snap["quotes"]["kalshi"]["T1"]["bid"] == 0.40 and snap["quotes"]["kalshi"]["T1"]["ask"] == 0.42


def test_missing_credentials_is_a_named_state_not_a_crash(monkeypatch):
    stop = threading.Event()
    stream = vw.PolymarketUSStream(vw.QuoteBook(), stop, lambda: ["s"],
                                   connect=lambda *a, **k: pytest.fail("must not connect"))

    def _no_creds():
        raise RuntimeError("api_key_id_absent")

    monkeypatch.setattr(stream, "headers", _no_creds)
    monkeypatch.setattr(stop, "wait", lambda *_: stop.set() or True)
    stream.run()
    assert stream.status["state"] == "no_credentials:RuntimeError"


def test_polymarket_subscriptions_chunk_at_the_documented_cap():
    stop = threading.Event()
    ws = _ScriptedWS([], stop)
    stream = vw.PolymarketUSStream(vw.QuoteBook(), stop, lambda: [])
    stream.subscribe(ws, [f"s{i}" for i in range(250)])
    assert [len(m["subscribe"]["marketSlugs"]) for m in ws.sent] == [100, 100, 50]
    assert {m["subscribe"]["subscriptionType"] for m in ws.sent} == {"SUBSCRIPTION_TYPE_MARKET_DATA_LITE"}


# --- overlay ---------------------------------------------------------------------


def _doc(venue, key, bid, ask, at):
    return {"quotes": {venue: {key: {"bid": bid, "ask": ask, "at": at}}}}


def test_kalshi_overlay_patches_fresh_quotes_only():
    markets = [{"ticker": "KXNBAGAME-26DEC06BOSNYK-BOS", "yes_ask_dollars": "0.5000", "no_ask_dollars": "0.5200"},
               {"ticker": "OTHER", "yes_ask_dollars": "0.3000", "no_ask_dollars": "0.7200"}]
    doc = _doc("kalshi", "KXNBAGAME-26DEC06BOSNYK-BOS", 0.58, 0.60, NOW - 2)
    out = vw.overlay_kalshi_markets(markets, doc=doc, now=NOW)
    assert out[0]["yes_ask_dollars"] == "0.6000" and out[0]["no_ask_dollars"] == "0.4200"
    assert out[0]["quote_source"] == "ws" and out[0]["ws_quote_age_s"] == 2.0
    assert out[0]["yes_probability"] is not None  # derived fields recomputed from the new asks
    assert "quote_source" not in out[1]
    stale = [{"ticker": "KXNBAGAME-26DEC06BOSNYK-BOS", "yes_ask_dollars": "0.5000", "no_ask_dollars": "0.5200"}]
    vw.overlay_kalshi_markets(stale, doc=_doc("kalshi", "KXNBAGAME-26DEC06BOSNYK-BOS", 0.58, 0.60, NOW - 60), now=NOW)
    assert stale[0]["yes_ask_dollars"] == "0.5000"


def test_polymarket_overlay_respects_the_yes_leg_and_copies_rows():
    row = {"slug": "s", "outcomes": '["Celtics","Knicks"]', "outcomePrices": '["0.50","0.52"]', "yesLegIndex": 1}
    out = vw.overlay_polymarket_rows([row], doc=_doc("polymarket_us", "s", 0.55, 0.57, NOW - 1), now=NOW)
    assert json.loads(out[0]["outcomePrices"]) == ["0.4500", "0.5700"]
    assert row["outcomePrices"] == '["0.50","0.52"]', "the shared slate row must not be mutated"
    no_leg = {"slug": "s", "outcomePrices": '["0.50","0.52"]'}
    assert vw.overlay_polymarket_rows([no_leg], doc=_doc("polymarket_us", "s", 0.55, 0.57, NOW), now=NOW)[0] is no_leg


# --- switches (reachability: off != on) --------------------------------------------


def test_stream_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(vw.ENABLE_ENV, raising=False)
    assert vw.start_venue_ws_quotes() == {"started": False, "reason": "disabled"}


def test_markets_from_state_overlay_is_off_unless_switched_on(monkeypatch):
    from pipeline import kalshi_odds_refresh as kor

    ticker = "KXNBAGAME-26DEC06BOSNYK-BOS"
    payload = {"series": {"KXNBAGAME": {"markets": [
        {"ticker": ticker, "status": "active", "yes_ask_dollars": "0.5000", "no_ask_dollars": "0.5200"}]}}}
    import time as _time

    monkeypatch.setattr(vw, "read_quotes", lambda now=None: _doc("kalshi", ticker, 0.58, 0.60, _time.time()))
    monkeypatch.delenv(vw.OVERLAY_ENV, raising=False)
    off = kor.markets_from_state(payload)
    monkeypatch.setenv(vw.OVERLAY_ENV, "1")
    on = kor.markets_from_state(payload)
    assert off[0]["yes_ask_dollars"] == "0.5000"
    assert on[0]["yes_ask_dollars"] == "0.6000" and on[0]["quote_source"] == "ws"
    assert payload["series"]["KXNBAGAME"]["markets"][0]["yes_ask_dollars"] == "0.5000", "state never patched"


def test_publish_writes_one_document_with_stream_status():
    book = vw.QuoteBook(clock=lambda: NOW)
    book.update("kalshi", "T", 0.4, 0.42)
    stream = vw.KalshiStream(book, threading.Event(), lambda: [])
    written = {}
    doc = vw.publish_once(book, [stream], write=lambda path, d: written.update(path=str(path), doc=d))
    assert written["path"].replace("\\", "/").endswith("intelligence/venue_ws_quotes.json")
    assert doc["quotes"]["kalshi"]["T"]["ask"] == 0.42 and doc["streams"]["kalshi"]["state"] == "idle"
