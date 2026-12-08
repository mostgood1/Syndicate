"""Streamed Kalshi / Polymarket US quotes for in-play markets. Default OFF.

WHY. The in-play rail prices Kalshi from a REST tick every 120 s (300 s on one
role) and Polymarket US from a slate pull every 120-180 s. A basketball line
moves inside that gap, so a rail row can show a price that is minutes old. Both
venues publish a market-data websocket that pushes the top of book as it
changes (Kalshi flushes about once a second). Streaming the in-play markets
costs no OddsAPI credits and no extra REST calls.

SHAPE.
- `start_venue_ws_quotes()` runs on live-odds-worker only, behind
  `SYNDICATE_VENUE_WS_QUOTES` (absent = off). It starts one daemon thread per
  venue plus a publisher thread.
- Each venue thread holds one websocket and subscribes the markets that are in
  play now (`kalshi_in_play_tickers` / `polymarket_in_play_slugs`, re-read every
  `RESUBSCRIBE_S`). It writes each top-of-book update into a `QuoteBook`.
- The publisher writes the fresh quotes to ONE keyvalue document,
  `reports/intelligence/venue_ws_quotes.json`, every `PUBLISH_S`. It is the
  only writer of that key, so it never races the REST writers of
  `kalshi_markets.json` / the Polymarket slate.
- Readers overlay at READ time (`overlay_kalshi_markets`,
  `overlay_polymarket_rows`), under the same switch, and only with a quote
  newer than `MAX_QUOTE_AGE_S`. A stale or missing stream changes nothing, so
  the REST price stays the fallback.

NO NEW DEPENDENCY. The fleet venv has no websocket library, and installing
one is an env change on every role. RFC 6455 client framing is small enough to
own (`_WebSocket`): handshake, masked client frames, ping -> pong, close,
fragmented messages.

AUTH. Both venues require a signed handshake, even for market data (Kalshi:
`timestamp + "GET" + "/trade-api/ws/v2"`; Polymarket US: `timestamp + "GET" +
"/v1/ws/markets"`). The headers come from the existing signers
(`kalshi_auth.auth_headers`, `polymarket_us_auth.auth_headers`), so no
credential is read here. A missing credential is a NAMED refusal in the
status, never a crash.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Mapping, Sequence

ENABLE_ENV = "SYNDICATE_VENUE_WS_QUOTES"
OVERLAY_ENV = "SYNDICATE_VENUE_WS_OVERLAY"
KALSHI_WS_URL = "wss://api.elections.kalshi.com/trade-api/ws/v2"
POLYMARKET_US_WS_URL = "wss://api.polymarket.us/v1/ws/markets"
QUOTES_ARTIFACT = ("intelligence", "venue_ws_quotes.json")

PUBLISH_S = 3.0
RESUBSCRIBE_S = 60.0
MAX_QUOTE_AGE_S = 20.0
RECV_TIMEOUT_S = 5.0
# A connection that has delivered nothing for this long is presumed dead and
# reopened. Kalshi pings after 10 s of silence; Polymarket sends heartbeats.
IDLE_RECONNECT_S = 60.0
BACKOFF_S = (2.0, 5.0, 15.0, 30.0, 60.0)
POLYMARKET_SLUGS_PER_SUB = 100  # documented cap per subscription
# In-play window: a game is "in play" from its start until this long after.
IN_PLAY_WINDOW_S = {"default": 4 * 3600.0, "mlb": 5 * 3600.0, "soccer": 2.5 * 3600.0}
# Polymarket US soccer slugs carry a competition code, not "soccer".
_SOCCER_LEAGUES = frozenset({"epl", "lal", "sea", "bun", "lg1", "ere", "por", "efl", "mls", "lmx", "ucl", "uel", "soccer"})
# Kalshi game markets close at the scheduled end plus a buffer; a market whose
# close is within this horizon is treated as in play (or about to be).
KALSHI_CLOSE_HORIZON_S = 6 * 3600.0
MAX_KALSHI_TICKERS = 5000
MAX_POLYMARKET_SLUGS = 1500


def _flag(name: str) -> bool:
    return str(os.environ.get(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def venue_ws_quotes_enabled() -> bool:
    """The streams run only when this is set. Absent = off."""
    return _flag(ENABLE_ENV)


def venue_ws_overlay_enabled() -> bool:
    """Readers overlay streamed quotes only when this is set. Absent = off.

    Separate from the stream switch so the stream can run and be measured
    (quote counts, ages, agreement with REST) before any price it carries
    reaches a decision. Turning this on is a betting change.
    """
    return _flag(OVERLAY_ENV)


def _print(msg: str) -> None:
    print(f"[venue_ws_quotes] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Minimal RFC 6455 client
# ---------------------------------------------------------------------------

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
MAX_MESSAGE_BYTES = 16 * 1024 * 1024


class WebSocketClosed(ConnectionError):
    """The peer closed, the socket died, or the stream broke protocol."""


def encode_frame(opcode: int, payload: bytes, *, mask_key: bytes | None = None) -> bytes:
    """One FIN frame, masked (every client-to-server frame must be masked)."""
    mask_key = os.urandom(4) if mask_key is None else mask_key
    head = bytes([0x80 | (opcode & 0x0F)])
    n = len(payload)
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 1 << 16:
        head += bytes([0x80 | 126]) + struct.pack("!H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack("!Q", n)
    masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return head + mask_key + masked


def accept_key(client_key: str) -> str:
    return base64.b64encode(hashlib.sha1((client_key + _GUID).encode("ascii")).digest()).decode("ascii")


class _WebSocket:
    """A blocking websocket over one TLS socket. Not thread-safe for sends;
    each venue thread owns its connection."""

    def __init__(self, sock: Any):
        self._sock = sock
        self._buf = b""

    @classmethod
    def connect(cls, url: str, headers: Mapping[str, str], *, timeout: float = 15.0) -> "_WebSocket":
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "wss":
            raise ValueError("wss_only")
        host = parts.hostname or ""
        port = parts.port or 443
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        raw = socket.create_connection((host, port), timeout=timeout)
        try:
            sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            lines = [
                f"GET {path} HTTP/1.1",
                f"Host: {host}",
                "Upgrade: websocket",
                "Connection: Upgrade",
                f"Sec-WebSocket-Key: {key}",
                "Sec-WebSocket-Version: 13",
            ]
            skip = {"host", "upgrade", "connection", "sec-websocket-key", "sec-websocket-version",
                    "content-type", "accept"}
            lines += [f"{k}: {v}" for k, v in headers.items() if k.lower() not in skip]
            sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("utf-8"))
            ws = cls(sock)
            status, response_headers = ws._read_handshake()
            if status != 101:
                # The status only: a body can echo request headers.
                raise WebSocketClosed(f"handshake_http_{status}")
            if response_headers.get("sec-websocket-accept") != accept_key(key):
                raise WebSocketClosed("handshake_bad_accept")
            sock.settimeout(RECV_TIMEOUT_S)
            return ws
        except BaseException:
            raw.close()
            raise

    def _read_handshake(self) -> tuple[int, dict[str, str]]:
        while b"\r\n\r\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise WebSocketClosed("handshake_eof")
            self._buf += chunk
            if len(self._buf) > 65536:
                raise WebSocketClosed("handshake_too_long")
        head, self._buf = self._buf.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        try:
            status = int(lines[0].split()[1])
        except (IndexError, ValueError):
            raise WebSocketClosed("handshake_unreadable") from None
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        return status, headers

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise WebSocketClosed("eof")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read_frame(self) -> tuple[bool, int, bytes]:
        b0, b1 = self._read_exact(2)
        fin, opcode = bool(b0 & 0x80), b0 & 0x0F
        n = b1 & 0x7F
        if n == 126:
            (n,) = struct.unpack("!H", self._read_exact(2))
        elif n == 127:
            (n,) = struct.unpack("!Q", self._read_exact(8))
        if n > MAX_MESSAGE_BYTES:
            raise WebSocketClosed("frame_too_large")
        mask = self._read_exact(4) if b1 & 0x80 else None
        payload = self._read_exact(n) if n else b""
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload

    def send_text(self, text: str) -> None:
        self._sock.sendall(encode_frame(OP_TEXT, text.encode("utf-8")))

    def send_json(self, obj: Any) -> None:
        self.send_text(json.dumps(obj, separators=(",", ":")))

    def recv(self) -> str | None:
        """The next text message, or None on a receive timeout (so the caller
        can check its stop flag). Control frames are handled here."""
        parts: list[bytes] = []
        first_op: int | None = None
        while True:
            try:
                fin, opcode, payload = self._read_frame()
            except (socket.timeout, TimeoutError):
                if parts:
                    continue  # mid-message: keep reading
                return None
            except (OSError, ssl.SSLError) as exc:
                raise WebSocketClosed(type(exc).__name__) from None
            if opcode == OP_PING:
                self._sock.sendall(encode_frame(OP_PONG, payload))
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else None
                try:
                    self._sock.sendall(encode_frame(OP_CLOSE, payload[:2]))
                except OSError:
                    pass
                raise WebSocketClosed(f"close_{code}")
            if opcode in (OP_TEXT, OP_BINARY):
                first_op, parts = opcode, [payload]
            elif opcode == OP_CONT and first_op is not None:
                parts.append(payload)
            else:
                raise WebSocketClosed(f"bad_opcode_{opcode}")
            if fin:
                data = b"".join(parts)
                return data.decode("utf-8", errors="replace")

    def close(self) -> None:
        try:
            self._sock.sendall(encode_frame(OP_CLOSE, struct.pack("!H", 1000)))
        except OSError:
            pass
        try:
            self._sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Quote store and parsers
# ---------------------------------------------------------------------------


def _prob(value: Any) -> float | None:
    """A price as a probability in [0, 1], from a dollar string or a {value} dict."""
    if isinstance(value, Mapping):
        value = value.get("value")
    try:
        p = float(value)
    except (TypeError, ValueError):
        return None
    return p if 0.0 <= p <= 1.0 else None


class QuoteBook:
    """Latest top of book per (venue, key). Thread-safe."""

    def __init__(self, clock: Callable[[], float] = time.time):
        self._lock = threading.Lock()
        self._quotes: dict[str, dict[str, dict[str, Any]]] = {"kalshi": {}, "polymarket_us": {}}
        self._counts: dict[str, int] = {"kalshi": 0, "polymarket_us": 0}
        self._clock = clock

    def update(self, venue: str, key: str, bid: float | None, ask: float | None,
               venue_ts: float | None = None) -> None:
        if not key or (bid is None and ask is None):
            return
        with self._lock:
            row = self._quotes.setdefault(venue, {}).setdefault(key, {})
            if bid is not None:
                row["bid"] = bid
            if ask is not None:
                row["ask"] = ask
            row["at"] = self._clock()
            if venue_ts is not None:
                row["venue_ts"] = venue_ts
            self._counts[venue] = self._counts.get(venue, 0) + 1

    def snapshot(self, *, max_age_s: float = MAX_QUOTE_AGE_S) -> dict[str, Any]:
        now = self._clock()
        with self._lock:
            out = {
                venue: {k: dict(v) for k, v in rows.items() if now - v.get("at", 0) <= max_age_s}
                for venue, rows in self._quotes.items()
            }
            counts = dict(self._counts)
        return {"written_at": now, "quotes": out, "updates_total": counts}

    def prune(self, *, older_than_s: float = 3600.0) -> None:
        now = self._clock()
        with self._lock:
            for rows in self._quotes.values():
                for k in [k for k, v in rows.items() if now - v.get("at", 0) > older_than_s]:
                    del rows[k]


def parse_kalshi_message(raw: str) -> tuple[str, float | None, float | None, float | None] | None:
    """`(ticker, yes_bid, yes_ask, venue_ts_seconds)` from a `ticker` message, else None."""
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(doc, Mapping) or doc.get("type") != "ticker":
        return None
    msg = doc.get("msg")
    if not isinstance(msg, Mapping):
        return None
    ticker = str(msg.get("market_ticker") or "")
    if not ticker:
        return None
    ts = msg.get("ts_ms")
    venue_ts = float(ts) / 1000.0 if isinstance(ts, (int, float)) else None
    return ticker, _prob(msg.get("yes_bid_dollars")), _prob(msg.get("yes_ask_dollars")), venue_ts


def parse_polymarket_us_message(raw: str) -> tuple[str, float | None, float | None, float | None] | None:
    """`(slug, best_bid, best_ask, None)` from a market-data message, else None.

    Accepts the lite (`marketDataLite`: bestBid/bestAsk) and full (`marketData`:
    bids/offers, best first) shapes. Prices are the LONG side's, as on the
    venue's book.
    """
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(doc, Mapping):
        return None
    lite = doc.get("marketDataLite")
    if isinstance(lite, Mapping):
        slug = str(lite.get("marketSlug") or "")
        return (slug, _prob(lite.get("bestBid")), _prob(lite.get("bestAsk")), None) if slug else None
    full = doc.get("marketData")
    if isinstance(full, Mapping):
        slug = str(full.get("marketSlug") or "")
        bids, offers = full.get("bids") or [], full.get("offers") or []
        bid = _prob(bids[0].get("px")) if bids and isinstance(bids[0], Mapping) else None
        ask = _prob(offers[0].get("px")) if offers and isinstance(offers[0], Mapping) else None
        return (slug, bid, ask, None) if slug else None
    return None


# ---------------------------------------------------------------------------
# What to subscribe
# ---------------------------------------------------------------------------


def _epoch(stamp: Any) -> float | None:
    if isinstance(stamp, (int, float)):
        return float(stamp)
    if not isinstance(stamp, str) or not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return None


def kalshi_in_play_tickers(markets: Iterable[Mapping[str, Any]], *, now: float | None = None) -> list[str]:
    """Open markets that close within `KALSHI_CLOSE_HORIZON_S` (game in play or
    about to be), soonest-closing first, capped at `MAX_KALSHI_TICKERS`."""
    now = time.time() if now is None else now
    picked: list[tuple[float, str]] = []
    for m in markets:
        ticker = str(m.get("ticker") or "")
        status = str(m.get("status") or "").lower()
        if not ticker or status not in {"active", "open", ""}:
            continue
        close = _epoch(m.get("close_time"))
        if close is None or not (now < close <= now + KALSHI_CLOSE_HORIZON_S):
            continue
        picked.append((close, ticker))
    picked.sort()
    return [t for _, t in picked[:MAX_KALSHI_TICKERS]]


def polymarket_in_play_slugs(rows: Iterable[Mapping[str, Any]], *, now: float | None = None) -> list[str]:
    """Orderable markets whose game started and is inside its in-play window."""
    now = time.time() if now is None else now
    picked: list[tuple[float, str]] = []
    for r in rows:
        slug = str(r.get("slug") or "")
        if not slug or r.get("orderable") is False:
            continue
        start = _epoch(r.get("gameStartTime"))
        if start is None:
            continue
        league = slug.split("-")[1] if slug.count("-") >= 2 else ""
        if league in _SOCCER_LEAGUES:
            league = "soccer"
        window = IN_PLAY_WINDOW_S.get(league, IN_PLAY_WINDOW_S["default"])
        if start - 600.0 <= now <= start + window:
            picked.append((start, slug))
    picked.sort()
    return [s for _, s in picked[:MAX_POLYMARKET_SLUGS]]


def _read_kalshi_markets() -> list[dict[str, Any]]:
    from pipeline.kalshi_odds_refresh import markets_artifact_path, markets_from_state
    from syndicate.features.shared.refresh_state_store import read_json_file

    return markets_from_state(read_json_file(markets_artifact_path()), overlay=False)


def _read_polymarket_rows() -> list[Mapping[str, Any]]:
    from syndicate.features.shared.polymarket_board_join import load_polymarket_markets

    rows, _ = load_polymarket_markets(overlay=False)
    return rows


# ---------------------------------------------------------------------------
# Stream loops
# ---------------------------------------------------------------------------


class _Stream:
    """One venue's connect -> subscribe -> read loop, with reconnect."""

    venue = ""
    url = ""

    def __init__(self, book: QuoteBook, stop: threading.Event, keys_fn: Callable[[], list[str]],
                 *, connect: Callable[..., Any] = _WebSocket.connect, clock: Callable[[], float] = time.time):
        self.book, self.stop, self.keys_fn = book, stop, keys_fn
        self._connect, self._clock = connect, clock
        self.status: dict[str, Any] = {"state": "idle", "connects": 0, "errors": {}, "subscribed": 0}
        self._subscribed: set[str] = set()
        self._next_id = 1

    def headers(self) -> dict[str, str]:  # pragma: no cover - overridden
        raise NotImplementedError

    def subscribe(self, ws: Any, keys: Sequence[str]) -> None:  # pragma: no cover - overridden
        raise NotImplementedError

    def parse(self, raw: str):  # pragma: no cover - overridden
        raise NotImplementedError

    def _err(self, reason: str) -> None:
        errors = self.status["errors"]
        errors[reason] = errors.get(reason, 0) + 1
        self.status["last_error"] = reason

    def run(self) -> None:
        attempt = 0
        while not self.stop.is_set():
            keys = self._keys()
            if not keys:
                self.status["state"] = "no_markets_in_play"
                self.stop.wait(RESUBSCRIBE_S)
                continue
            try:
                headers = self.headers()
            except Exception as exc:  # a missing credential is a named refusal
                self.status["state"] = f"no_credentials:{type(exc).__name__}"
                self.stop.wait(300.0)
                continue
            try:
                ws = self._connect(self.url, headers)
            except Exception as exc:
                self._err(str(exc) if isinstance(exc, WebSocketClosed) else type(exc).__name__)
                self.status["state"] = "reconnecting"
                self.stop.wait(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])
                attempt += 1
                continue
            self.status["connects"] += 1
            self.status["state"] = "connected"
            self._subscribed = set()
            try:
                self._session(ws, keys)
                attempt = 0
            except WebSocketClosed as exc:
                self._err(str(exc))
                attempt += 1
            except Exception as exc:  # never let one bad message kill the thread
                self._err(type(exc).__name__)
                attempt += 1
            finally:
                ws.close()
            if not self.stop.is_set():
                self.status["state"] = "reconnecting"
                self.stop.wait(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])

    def _keys(self) -> list[str]:
        try:
            return list(self.keys_fn())
        except Exception as exc:
            self._err(f"keys:{type(exc).__name__}")
            return []

    def _add(self, ws: Any, keys: Sequence[str]) -> None:
        new = [k for k in keys if k not in self._subscribed]
        if new:
            self.subscribe(ws, new)
            self._subscribed.update(new)
        self.status["subscribed"] = len(self._subscribed)

    def _session(self, ws: Any, keys: Sequence[str]) -> None:
        self._add(ws, keys)
        last_data = last_resub = self._clock()
        while not self.stop.is_set():
            raw = ws.recv()
            now = self._clock()
            if raw is not None:
                last_data = now
                parsed = self.parse(raw)
                if parsed:
                    key, bid, ask, venue_ts = parsed
                    self.book.update(self.venue, key, bid, ask, venue_ts)
                else:
                    self._note_control(raw)
            elif now - last_data > IDLE_RECONNECT_S:
                raise WebSocketClosed("idle")
            if now - last_resub >= RESUBSCRIBE_S:
                last_resub = now
                self._add(ws, self._keys())

    def _note_control(self, raw: str) -> None:
        if '"error"' in raw:
            self._err("venue_error")
            self.status["last_venue_error"] = raw[:200]


class KalshiStream(_Stream):
    venue = "kalshi"
    url = KALSHI_WS_URL

    def headers(self) -> dict[str, str]:
        from syndicate.features.shared.kalshi_auth import auth_headers

        return auth_headers("GET", self.url.replace("wss://", "https://", 1))

    def subscribe(self, ws: Any, keys: Sequence[str]) -> None:
        # A repeated subscribe on the same channel adds markets to its sid.
        for i in range(0, len(keys), 500):
            ws.send_json({"id": self._next_id, "cmd": "subscribe",
                          "params": {"channels": ["ticker"], "market_tickers": list(keys[i:i + 500])}})
            self._next_id += 1

    def parse(self, raw: str):
        return parse_kalshi_message(raw)


class PolymarketUSStream(_Stream):
    venue = "polymarket_us"
    url = POLYMARKET_US_WS_URL

    def headers(self) -> dict[str, str]:
        from syndicate.features.shared.polymarket_us_auth import auth_headers

        return auth_headers("GET", self.url.replace("wss://", "https://", 1))

    def subscribe(self, ws: Any, keys: Sequence[str]) -> None:
        for i in range(0, len(keys), POLYMARKET_SLUGS_PER_SUB):
            ws.send_json({"subscribe": {
                "requestId": f"syndicate-md-{self._next_id}",
                "subscriptionType": "SUBSCRIPTION_TYPE_MARKET_DATA_LITE",
                "marketSlugs": list(keys[i:i + POLYMARKET_SLUGS_PER_SUB]),
            }})
            self._next_id += 1

    def parse(self, raw: str):
        return parse_polymarket_us_message(raw)

    def _note_control(self, raw: str) -> None:
        if raw.startswith('{"heartbeat"'):
            return
        super()._note_control(raw)


# ---------------------------------------------------------------------------
# Publisher, start, status
# ---------------------------------------------------------------------------

_STATE: dict[str, Any] = {}
_STATE_LOCK = threading.Lock()


def _quotes_path():
    from syndicate.features.shared.refresh_state_store import reports_root

    return reports_root().joinpath(*QUOTES_ARTIFACT)


def publish_once(book: QuoteBook, streams: Sequence[_Stream], write: Callable[[Any, Any], Any] | None = None) -> dict[str, Any]:
    if write is None:
        from syndicate.features.shared.refresh_state_store import write_json_file as write
    doc = book.snapshot()
    doc["streams"] = {s.venue: dict(s.status, errors=dict(s.status.get("errors") or {})) for s in streams}
    write(_quotes_path(), doc)
    return doc


def _publisher(book: QuoteBook, streams: Sequence[_Stream], stop: threading.Event) -> None:
    last_log = 0.0
    while not stop.wait(PUBLISH_S):
        try:
            doc = publish_once(book, streams)
            book.prune()
            now = time.time()
            if now - last_log >= 300.0:
                last_log = now
                counts = {v: len(q) for v, q in doc["quotes"].items()}
                _print(f"PUBLISH fresh={counts} updates_total={doc['updates_total']} "
                       f"streams={ {v: s.get('state') for v, s in doc['streams'].items()} }")
        except Exception as exc:
            _print(f"PUBLISH_FAILED {type(exc).__name__}")


def start_venue_ws_quotes() -> dict[str, Any]:
    """Start the streams once per process. Returns why it did not, if it did not."""
    if not venue_ws_quotes_enabled():
        return {"started": False, "reason": "disabled"}
    with _STATE_LOCK:
        if _STATE.get("started"):
            return {"started": False, "reason": "already_running"}
        stop = threading.Event()
        book = QuoteBook()
        streams = [
            KalshiStream(book, stop, lambda: kalshi_in_play_tickers(_read_kalshi_markets())),
            PolymarketUSStream(book, stop, lambda: polymarket_in_play_slugs(_read_polymarket_rows())),
        ]
        threads = [threading.Thread(target=s.run, name=f"venue-ws-{s.venue}", daemon=True) for s in streams]
        threads.append(threading.Thread(target=_publisher, args=(book, streams, stop),
                                        name="venue-ws-publisher", daemon=True))
        for t in threads:
            t.start()
        _STATE.update(started=True, stop=stop, book=book, streams=streams)
    _print("STARTED kalshi + polymarket_us")
    return {"started": True}


def stop_venue_ws_quotes() -> None:
    with _STATE_LOCK:
        stop = _STATE.pop("stop", None)
        _STATE.clear()
    if stop is not None:
        stop.set()


# ---------------------------------------------------------------------------
# Read-time overlay
# ---------------------------------------------------------------------------

_SNAPSHOT_CACHE: dict[str, Any] = {"at": 0.0, "doc": None}
_SNAPSHOT_TTL_S = 1.0


def read_quotes(*, now: float | None = None) -> Mapping[str, Any] | None:
    """The published snapshot, read at most once a second per process."""
    now = time.time() if now is None else now
    if now - _SNAPSHOT_CACHE["at"] < _SNAPSHOT_TTL_S:
        return _SNAPSHOT_CACHE["doc"]
    doc = None
    try:
        from syndicate.features.shared.refresh_state_store import read_json_file

        doc = read_json_file(_quotes_path())
    except Exception:
        doc = None
    _SNAPSHOT_CACHE.update(at=now, doc=doc if isinstance(doc, Mapping) else None)
    return _SNAPSHOT_CACHE["doc"]


def _fresh(venue: str, doc: Mapping[str, Any] | None, now: float, max_age_s: float) -> dict[str, Mapping[str, Any]]:
    if not isinstance(doc, Mapping):
        return {}
    quotes = (doc.get("quotes") or {}).get(venue) or {}
    return {k: q for k, q in quotes.items()
            if isinstance(q, Mapping) and now - float(q.get("at") or 0) <= max_age_s}


def _dollars(p: float) -> str:
    return f"{p:.4f}"


def overlay_kalshi_markets(markets: list[dict[str, Any]], *, doc: Mapping[str, Any] | None = None,
                           now: float | None = None, max_age_s: float = MAX_QUOTE_AGE_S) -> list[dict[str, Any]]:
    """Replace each market's asks with a streamed quote fresher than `max_age_s`.

    YES ask = the streamed yes ask; NO ask = 1 - the streamed yes bid. A side
    the stream does not carry keeps its REST value. Each patched market gets
    `quote_source="ws"` and `ws_quote_age_s`. Returns the same list, so a
    caller that ignores the return value still sees the patch.
    """
    now = time.time() if now is None else now
    fresh = _fresh("kalshi", read_quotes(now=now) if doc is None else doc, now, max_age_s)
    if not fresh:
        return markets
    from pipeline.kalshi_odds_refresh import _derived_lean_fields

    for m in markets:
        q = fresh.get(str(m.get("ticker") or ""))
        if not q:
            continue
        changed = False
        if q.get("ask") is not None:
            m["yes_ask_dollars"] = _dollars(float(q["ask"]))
            changed = True
        if q.get("bid") is not None:
            m["no_ask_dollars"] = _dollars(1.0 - float(q["bid"]))
            changed = True
        if changed:
            m.update(_derived_lean_fields(m))
            m["quote_source"] = "ws"
            m["ws_quote_age_s"] = round(now - float(q.get("at") or now), 1)
    return markets


def overlay_polymarket_rows(rows: list[Mapping[str, Any]], *, doc: Mapping[str, Any] | None = None,
                            now: float | None = None, max_age_s: float = MAX_QUOTE_AGE_S) -> list[Mapping[str, Any]]:
    """Replace `outcomePrices` with the streamed long-side ask / short-side ask.

    The long side's price goes at `yesLegIndex`; the other side gets 1 - the
    best bid. A row without a readable `yesLegIndex`, or a non-binary row, is
    left as it was. Rows are copied, never mutated, because the slate list may
    be shared.
    """
    now = time.time() if now is None else now
    fresh = _fresh("polymarket_us", read_quotes(now=now) if doc is None else doc, now, max_age_s)
    if not fresh:
        return rows
    out: list[Mapping[str, Any]] = []
    for r in rows:
        q = fresh.get(str(r.get("slug") or ""))
        idx = r.get("yesLegIndex")
        if not q or idx not in (0, 1) or q.get("ask") is None or q.get("bid") is None:
            out.append(r)
            continue
        prices = [None, None]
        prices[idx] = _dollars(float(q["ask"]))
        prices[1 - idx] = _dollars(1.0 - float(q["bid"]))
        patched = dict(r)
        patched["outcomePrices"] = json.dumps(prices)
        patched["quote_source"] = "ws"
        patched["ws_quote_age_s"] = round(now - float(q.get("at") or now), 1)
        out.append(patched)
    return out
