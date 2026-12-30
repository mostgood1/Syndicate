"""Per-book, per-timestamp odds quotes -- the record CLV and best-price work needs.

WHY THIS IS A SEPARATE ARTIFACT FAMILY (#208/#209)
--------------------------------------------------
Every sport's OddsAPI call already returns 5-8 US books per market. Most of our
fetchers then keep exactly one and throw the rest away (#209 Class A), and the
one basketball fetcher that keeps them all writes to a file `odds_history` never
reads (#209 Class B). The consequence measured 2026-08-05: every ROI number in
#186-#204 was graded against one arbitrarily-chosen bookmaker, and closing-line
capture sat at 2.13% (MLB) / 6.85% (WNBA), game markets only.

The obvious fix -- add a `bookmaker` dimension to `odds_history` -- was measured
and rejected. That shard is already 54MB at 3,682 MLB market keys (~14.7KB/key
at 20 history entries); restoring ~5 books to the 3,437 prop keys would put it
near 250MB, written AND published every cycle on 2GB services. Worse, four
existing consumers assume one book per game and would silently pick an arbitrary
one instead of breaking loudly:
  - mlb/cards.py `_tracked_game_lines_index` keys on the team pair only, and its
    commence_time tiebreak ties for every book of the same game;
  - odds_refresh_tracking `_flatten_mlb_game_lines` omits book from `key_cols`,
    so `.first()`/`.last()` in `_persist_tracking_snapshot` would land on
    different books and report a cross-book spread as a line MOVE;
  - live_refresh_loop `_mlb_sim_input_fingerprint_by_game` would fold every
    book's line into one game's hash, so any single book twitching triggers a
    resim -- a resim storm, on the 4GB worker;
  - mlb/cards.py's odds-history movement badges take `next(...)` first-match.

So `odds_history` keeps its current single-book, display-oriented shape, and the
per-book truth lives here instead: one flat JSONL row per (event, book, market,
selection, price) observation, append-only, published cross-service.

WHAT THIS BUYS
--------------
Closing lines stop needing a stamp. `odds_refresh_tracking.py:1599` can only
stamp a close on a pregame->live transition, which it detects from
`commence_time` or live text markers -- and MLB prop keys carry neither (they
are literally `player_name=...|market=...|selection=...`), which is why prop
closing capture is structurally zero rather than merely low. Every row here
carries `commence_time`, so the closing line is simply the last observation
before it: a lookup, not an inference, and correct retroactively for any row
already written.

Dedupe is against the LAST value seen for a quote key, not against the whole
file -- so an unchanged price is not re-appended every 60-second cycle, but a
line that moves away and comes back is still recorded both times. The last-value
map lives in a small sidecar rather than by re-reading the JSONL, because
re-reading a tens-of-MB file every cycle on the odds worker is the same class of
mistake this module exists to avoid.
"""

from __future__ import annotations

import gzip
import json
import os
import time
import uuid
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from syndicate.features.shared.opportunity_signals import consensus_vigged_price
from syndicate.features.shared.process_liveness import lock_file_exclusive
from syndicate.features.shared.process_liveness import unlock_file
from syndicate.features.shared.refresh_state_store import data_root

# Kept deliberately flat and uniform across sports. A consumer that can read
# MLB's rows can read WNBA's without a per-sport branch -- the thing the current
# odds_history snapshot-path routing (one bespoke file list per sport) does not
# give us.
QUOTE_FIELDS: tuple[str, ...] = (
    "captured_at",
    "snapshot_ts",
    # TWO CLOCKS, NEVER CONFLATED.
    #
    # `captured_at` is when OUR loop looked. `book_updated_at` is OddsAPI's
    # per-market `last_update` -- when ODDSAPI last refreshed the market, NOT
    # when the book moved the number. Measured NBA 11-15 (lane
    # `momentum-lag-study`): p99 3.1 min behind captured_at even on 51,475
    # first sightings, 0 over 30 min, so it cannot date a price move.
    # They fail independently and the difference is the diagnostic: a price
    # whose OddsAPI refresh is four hours old but which we polled 30 seconds ago is
    # a DEAD MARKET, and every surface in this repo currently renders it as
    # fresh, because loop time was the only clock available.
    #
    # Deliberately None when the source did not give us one -- NOT defaulted to
    # captured_at. `snapshot_ts` above does fall back to captured_at and is kept
    # only for the consumers written against it; anything reasoning about
    # freshness must read this field and treat None as unknown. Falling back
    # here would silently recreate the exact conflation this exists to remove.
    "book_updated_at",
    "sport",
    "date",
    "kind",
    "event_id",
    "commence_time",
    "home_team",
    "away_team",
    "bookmaker",
    "market",
    "segment",
    "selection",
    "player_name",
    "line",
    "price",
)

# Identity of a quote across time. Everything that distinguishes one price from
# another EXCEPT the price and line themselves, which are what we watch move.
_KEY_FIELDS: tuple[str, ...] = (
    "sport",
    "kind",
    "event_id",
    "bookmaker",
    "segment",
    "market",
    "selection",
    "player_name",
    # `line` belongs here and its absence was a real defect (found by
    # test_line_selects_the_right_total, 2026-08-06). Alternate lines arrive as
    # separate outcomes in one payload, so without it FanDuel's total over 8.5
    # and over 9.0 shared a key and the within-call dedupe dropped the second as
    # a duplicate -- 6 rows considered, 5 appended. Totals 8.5 and 9.0 are
    # different bets, and collapsing them makes the best price across books a
    # comparison of prices for different wagers.
    #
    # Consequence worth knowing: a book MOVING its line now mints a new key
    # rather than updating one, so both observations persist. That is the right
    # behaviour for an append-only log -- movement is read off the time series,
    # not inferred from one mutating row.
    "line",
)


# ---------------------------------------------------------------------------
# WHICH SPORTS MAY CAPTURE A VENUE'S GAME LINES, NOT JUST ITS PROPS.
# ---------------------------------------------------------------------------
#
# The props-only bound on `quote_rows_from_*_matches` exists because
# `_KEY_FIELDS` carries NO `source`, so a directly-captured venue row and
# OddsAPI's copy of the same market share a key and ALTERNATE rather than
# merge -- every alternation reads as a price change that never happened.
#
# THAT PREMISE IS SPORT-SPECIFIC, AND FOR SOCCER IT IS MEASURABLY FALSE.
# The collision needs OddsAPI to be writing exchange rows for that sport.
# Measured on production shards:
#
#     mlb    2026-08-31   2,350 polymarket GAME rows, 26,710 exchange quotes
#     soccer 2026-08-31   0 exchange rows of ANY kind in 35,672
#     soccer 08-31..09-05  0 exchange rows of ANY kind in 92,795 (six dates)
#     soccer 2026-09-01    0 of 6,205, re-read 23:5xZ after 51 Kalshi soccer
#                          matches existed -- so the zero is current, not stale
#
# There is nothing for a soccer venue row to collide WITH, so the bound costs
# the entire soccer capture and buys nothing. MLB keeps it, because there the
# collision is real and measured.
#
# **THE CONDITION THAT INVALIDATES THIS IS NAMED SO IT CAN BE RE-CHECKED:** if
# OddsAPI ever starts carrying exchange (kalshi/polymarket/novig/prophetx) rows
# for soccer, the alternation returns for exactly these keys. `_capture_*`
# emits `game_lines=` so the volume is visible, and the grid already refuses an
# unstamped direct-feed venue row (`book_grid.drop_from_grid`), which bounds
# the damage to the quote log's own movement series rather than the board.
# Re-measure with: count `bookmaker in {kalshi,polymarket}` rows in a soccer
# shard; a non-zero that this capture did not write is the signal to revert.
#
# NOT a blanket relaxation and NOT the `source`-in-`_KEY_FIELDS` fix, which
# remains the real remedy and remains unbuilt --
# `tests/test_direct_feed_provenance.py::test_the_source_stamp_is_NOT_in_the_dedup_key`
# still pins that condition and still passes.
#
# NHL JOINED 2026-11-01 ON THE SAME MEASUREMENT (lane nhl-venue-price-gap).
# The fleet's NHL shards for 10-31 and 11-01 held 0 exchange rows of any kind in
# 71,341 quotes: NHL's game lines are fetched without `us_ex`, so OddsAPI writes
# no Kalshi or Polymarket copy to collide with. The Kalshi join was already
# matching NHL game markets and this bound dropped every one, so 0 of 618 NHL
# DecisionRecords on 10-31 carried a venue price. The re-check condition above
# applies unchanged: adding `us_ex` to NHL's game-line regions re-creates the
# collision, so do that only together with removing `nhl` here.
#
# NCAAB JOINED 2026-11-03 ON THE SAME MEASUREMENT (lane ncaab-kalshi-pairing,
# todo #755 (b)). The fleet's NCAAB shards for 11-02..11-04 held 0 exchange rows
# of any kind in 194,619 quotes, all `kind=game`: NCAAB's lines are fetched
# without `us_ex`. Kalshi's men's game series were registered the same day, and
# NCAAB is game lines only, so without this every matched NCAAB market would be
# dropped here. The re-check condition is unchanged: `us_ex` on NCAAB's regions
# means removing `ncaab` here.
#
# WNCAAB JOINED 2026-11-04 ON THE SAME MEASUREMENT (lane wncaab-kalshi-pairing).
# The fleet's WNCAAB shards for 11-02..11-05 held 0 exchange rows in 8,483
# quotes, all `kind=game`. WNCAAB is game lines only, so without this every
# matched women's Kalshi market would be dropped here. Same re-check condition:
# `us_ex` on WNCAAB's regions means removing `wncaab` here.
_GAME_LINE_CAPTURE_SPORTS: frozenset[str] = frozenset({"soccer", "nhl", "ncaab", "wncaab"})


def sport_allows_game_line_capture(sport: Any) -> bool:
    """May this sport's venue GAME lines be captured, not just its props?

    One definition read by both venue capture sites. Two literals that must
    agree is the drift this module keeps paying for.
    """
    return str(sport or "").strip().lower() in _GAME_LINE_CAPTURE_SPORTS


def book_quotes_path(sport: str, date_str: str) -> Path:
    """The WRITE path for a shard. Always the plain `.jsonl`.

    Deliberately not gzip-aware: `append_book_quotes` opens this in "a" mode and
    an append to a gzip member would produce a file that decompresses to the
    first member only. Compression happens to CLOSED shards (see
    `compress_closed_shards`); today's shard is always plain text.
    """
    slug = str(sport or "").strip().lower()
    return data_root() / f"{slug}_source" / "tracking" / "book_quotes" / f"{str(date_str).strip()}.jsonl"


def kickoff_shard_date(row: Mapping[str, Any]) -> str | None:
    """The shard key for one quote row: the CENTRAL calendar day it kicks off.

    **WHY CENTRAL AND NOT UTC, which is the other obvious answer.** Every board
    reader asks for `YYYY-MM-DD` calendar dates -- `layer1_board.resolve_window_dates`
    produces them, `layer2_shortlist` loops them, `book_grid_artifact` is built
    one per date -- and the calendar those dates are counted in is CENTRAL:
    the anchor is `central_today_iso()`, `build_layer1_board` filters each row
    by its own Central game date, and `book_grid_artifact` says so outright
    ("the board rolls to the next slate date at midnight Central").

    A UTC-derived key is off by one for every kickoff after 7pm Central, which
    on a football slate is the marquee window. Measured on production
    2026-09-09: `NE @ SEA` commences `2026-09-10T00:20:00Z`, which the board
    itself renders `7:20P CT` on the **9th**. Under a UTC key that game's rows
    file under `2026-09-10` and a reader asking for the 9th finds nothing --
    the same class of bug `central_date_from_iso`'s own docstring was written
    for, and the same one `layer1_board.artifact_read_dates` exists to paper
    over on the READ side. Keying Central removes the need for the paper.

    Returns None when there is no parseable `commence_time`. **Deliberately not
    defaulted to today**: a row whose kickoff is unknown filed under today is
    indistinguishable from a row that really kicks off today, and the caller
    must be able to report the difference rather than misfile it silently.
    """
    from syndicate.features.shared.timezone import central_date_from_iso

    resolved = central_date_from_iso(row.get("commence_time") if isinstance(row, Mapping) else None)
    return resolved.isoformat() if resolved is not None else None


def bucket_quote_rows_by_kickoff_date(
    rows: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, list[Mapping[str, Any]]], list[Mapping[str, Any]]]:
    """Split quote rows into `{central_kickoff_date: rows}` plus the unfiled.

    Two return values on purpose. A caller that only got the dict would have no
    way to say how many rows it could not place, and "0 rows for this date" and
    "every row lost its commence_time" would render as the same number.
    """
    buckets: dict[str, list[Mapping[str, Any]]] = {}
    unfiled: list[Mapping[str, Any]] = []
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        shard_date = kickoff_shard_date(row)
        if not shard_date:
            unfiled.append(row)
            continue
        buckets.setdefault(shard_date, []).append(row)
    return buckets, unfiled


def _trusted_gzip_uncompressed_bytes(path: Path) -> int | None:
    """Uncompressed size from a `.gz` trailer, or None when it cannot be trusted.

    STRICT, and deliberately unlike `book_quotes_logical_bytes`. That function
    is a memory guard and must over-estimate when unsure; this one decides which
    file a reader gets, where over-estimating would send readers to a truncated
    `.gz`. So anything doubtful answers None and the caller keeps the plain file:
    not a gzip header, a trailer smaller than the compressed file (ISIZE wrapped,
    or the file was cut short -- a gzip member never expands), or any I/O error.
    """
    try:
        size = int(path.stat().st_size)
        if size < 18:  # smallest valid gzip member: 10-byte header + 8-byte trailer
            return None
        with path.open("rb") as handle:
            if handle.read(2) != b"\x1f\x8b":
                return None
            handle.seek(-4, os.SEEK_END)
            isize = int.from_bytes(handle.read(4), "little")
    except Exception:
        return None
    if isize < size:
        return None
    return isize


# (path, st_size, st_mtime_ns) -> whether the gzip stream decompressed cleanly to
# exactly its trailer's ISIZE. Bounded; a shard that changes gets a new key.
_GZIP_COMPLETE_CACHE: dict[tuple[str, int, int], bool] = {}


def _gzip_stream_is_complete(path: Path, expected_bytes: int) -> bool:
    """Decompress the whole `.gz` once and confirm it ends cleanly at `expected_bytes`.

    WHY THE TRAILER ALONE IS NOT ENOUGH, caught by
    `test_a_truncated_gz_never_wins`: a `.gz` cut mid-stream still starts with the
    gzip magic, and its last four bytes are then arbitrary compressed data, which
    reads as a plausible ISIZE. Only inflating to the end can tell. A truncated
    stream raises EOFError and a corrupt one fails its CRC, so both answer False
    and the reader keeps the plain file.

    Streaming, one chunk resident at a time, and cached per file signature, so
    the cost is paid once per process per shard, and only for a shard that
    exists in BOTH forms with a trailer claiming more data than the plain copy.
    """
    try:
        stat = path.stat()
    except OSError:
        return False
    key = (str(path), int(stat.st_size), int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))))
    cached = _GZIP_COMPLETE_CACHE.get(key)
    if cached is not None:
        return cached
    total = 0
    try:
        with gzip.open(path, "rb") as handle:
            while True:
                chunk = handle.read(8 * 1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
        complete = total == int(expected_bytes)
    except Exception:
        complete = False
    if len(_GZIP_COMPLETE_CACHE) >= 256:
        _GZIP_COMPLETE_CACHE.clear()
    _GZIP_COMPLETE_CACHE[key] = complete
    return complete


def resolve_book_quotes_path(sport: str, date_str: str) -> Path:
    """The READ path: whichever of the plain shard and its `.gz` holds MORE data.

    PLAIN WINS TIES AND ANY DOUBT. Mid-compaction the `.gz` exists before the
    original is removed, and only the original is guaranteed complete at that
    instant; an untrusted trailer (see `_trusted_gzip_uncompressed_bytes`) keeps
    it too.

    THE `.gz` WINS ONLY WHEN IT IS PROVABLY FULLER (2026-09-13). This used to
    return plain whenever it existed. Measured on refresh-worker: 18 shards
    (mlb 09-03..09-09, ncaaf 09-05, soccer 08-22..09-09) kept a plain copy that
    was SHORTER than its `.gz` and not a byte prefix of it -- e.g. mlb 09-03 plain
    140,224 lines vs gz 140,236 -- so every reader of those dates (book grid,
    CLV, actuals joins) silently read fewer rows than existed. Comparing the
    plain file's size with the gzip trailer costs two small reads per call.
    """
    plain = book_quotes_path(sport, date_str)
    packed = plain.with_name(plain.name + ".gz")
    if plain.is_file():
        if packed.is_file():
            packed_bytes = _trusted_gzip_uncompressed_bytes(packed)
            try:
                plain_bytes = int(plain.stat().st_size)
            except OSError:
                plain_bytes = None
            if (
                packed_bytes is not None
                and plain_bytes is not None
                and packed_bytes > plain_bytes
                and _gzip_stream_is_complete(packed, packed_bytes)
            ):
                return packed
        return plain
    if packed.is_file():
        return packed
    # Neither exists. Return the plain path so callers' `.is_file()` checks read
    # False against the name they expect in logs.
    return plain


def _state_path(sport: str, date_str: str) -> Path:
    return book_quotes_path(sport, date_str).with_suffix(".state.json")


def _open_book_quotes_text(path: Path):
    """Text-mode handle for a shard, transparently decompressing `.gz`.

    Streaming in both cases -- `gzip.open` inflates lazily, so a 5MB `.gz`
    holding 207MB of text still costs one buffer at a time, which is what makes
    `iter_book_quotes`' memory contract survive compression.
    """
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


# A deliberate, ONE-SHOT production reading of `resolve_book_quotes_path`
# (lane `book-quotes-prefer-fuller-copy`, user decision 2026-09-15 "force the
# book-quotes read"). The fuller-copy rule shipped in `57b67127` and stayed
# UNEXERCISED for two days: 634 cache evictions, all plain, because no consumer
# reads a closed past date on its own. Bump the version to take it again.
_RESOLVE_PROBE_VERSION = "2026-09-15-fuller-copy"
_RESOLVE_PROBE_SPORTS = ("mlb", "ncaaf", "soccer", "nfl", "wnba", "nba", "nhl", "ncaab")


def probe_dual_form_shards(*, sports: Iterable[str] | None = None, force: bool = False) -> dict[str, Any]:
    """Read every shard present as BOTH `<date>.jsonl` and `<date>.jsonl.gz` through the READ path.

    One `RESOLVE_PROBE` line per shard: which copy `resolve_book_quotes_path`
    chose, both byte figures it compared, and the line count through
    `_open_book_quotes_text` -- the same open `iter_book_quotes` and
    `read_book_quotes` use, so the count IS what a reader gets. Lines are
    counted, not parsed: one streaming pass, nothing retained.

    ONCE PER DISK, not per boot. A `.resolve_probe_<version>.done` marker is
    written into a sport's `book_quotes/` only when every shard there read
    without error, so a failed read is retried on the next boot and a clean one
    never costs a worker restart again (`#241`: periodic work is never free).

    Always ends with `RESOLVE_PROBE_DONE`, including when there is nothing to
    read, so "ran and found nothing" cannot be mistaken for "never ran".
    """
    summary: dict[str, Any] = {
        "version": _RESOLVE_PROBE_VERSION,
        "shards": 0,
        "chose_gz": 0,
        "chose_plain": 0,
        "errors": 0,
        "skipped_done": [],
    }
    for sport in tuple(sports) if sports is not None else _RESOLVE_PROBE_SPORTS:
        directory = book_quotes_path(sport, "probe").parent
        if not directory.is_dir():
            continue
        marker = directory / f".resolve_probe_{_RESOLVE_PROBE_VERSION}.done"
        if marker.exists() and not force:
            summary["skipped_done"].append(sport)
            continue
        sport_errors = 0
        for packed in sorted(directory.glob("*.jsonl.gz")):
            date_str = packed.name[: -len(".jsonl.gz")]
            plain = packed.with_name(f"{date_str}.jsonl")
            if not plain.is_file():
                continue
            record: dict[str, Any] = {"sport": sport, "date": date_str}
            try:
                chosen = resolve_book_quotes_path(sport, date_str)
                record["chosen"] = "gz" if chosen.suffix == ".gz" else "plain"
                record["plain_bytes"] = int(plain.stat().st_size)
                record["gz_trailer_bytes"] = _trusted_gzip_uncompressed_bytes(packed)
                with _open_book_quotes_text(chosen) as handle:
                    record["lines"] = sum(1 for _ in handle)
                summary["chose_gz" if record["chosen"] == "gz" else "chose_plain"] += 1
            except Exception as exc:  # noqa: BLE001 - a diagnostic must name, never raise
                record["error"] = f"{type(exc).__name__}: {exc}"
                sport_errors += 1
            summary["shards"] += 1
            print("[odds_book_quotes] RESOLVE_PROBE " + json.dumps(record, sort_keys=True), flush=True)
        summary["errors"] += sport_errors
        if sport_errors == 0:
            try:
                marker.write_text(f"{_RESOLVE_PROBE_VERSION}\n", encoding="utf-8")
            except OSError:
                pass
    print("[odds_book_quotes] RESOLVE_PROBE_DONE " + json.dumps(summary, sort_keys=True), flush=True)
    return summary


_RESOLVE_PROBE_STARTED = False


def start_resolve_probe_once(delay_seconds: float = 600.0) -> bool:
    """`start_resolve_probe_after`, at most once per PROCESS.

    Its caller, `run_disk_maintenance`, is called on every main-loop pass; the
    compaction and inventory threads it starts guard themselves the same way.
    The per-DISK marker inside `probe_dual_form_shards` is the second guard.
    """
    global _RESOLVE_PROBE_STARTED
    if _RESOLVE_PROBE_STARTED:
        return False
    _RESOLVE_PROBE_STARTED = True
    start_resolve_probe_after(delay_seconds)
    return True


def start_resolve_probe_after(delay_seconds: float = 600.0):
    """Run `probe_dual_form_shards` once, on a daemon timer, `delay_seconds` after boot.

    Delayed so it does not stack on the boot `DISK_COMPACTION` pass, which
    inflates the same shards (14:38:34-14:39:07Z on the 2026-09-15 boot).
    """
    import threading

    def _run() -> None:
        try:
            probe_dual_form_shards()
        except Exception as exc:  # noqa: BLE001 - never take the worker down
            print(f"[odds_book_quotes] RESOLVE_PROBE_FAILED {type(exc).__name__}: {exc}", flush=True)

    timer = threading.Timer(float(delay_seconds), _run)
    timer.daemon = True
    timer.start()
    print(
        f"[odds_book_quotes] RESOLVE_PROBE_SCHEDULED delay_s={float(delay_seconds):.0f} version={_RESOLVE_PROBE_VERSION}",
        flush=True,
    )
    return timer


def book_quotes_logical_bytes(path: Path) -> int:
    """UNCOMPRESSED size of a shard, in bytes.

    THIS IS A MEMORY GUARD INPUT, NOT A DISK FIGURE, and the distinction is the
    whole point. `book_quotes_read_affordable` multiplies shard size by 6.3 to
    project resident cost. Feeding it `st_size` for a compressed shard would
    under-report by the compression ratio -- measured 38.7x on
    mlb/2026-08-09 (207.4MB -> 5.4MB) -- so a shard that costs ~1.3GB resident
    would look like a 34MB one and sail through a guard built to stop exactly
    that. The guard would still be there, still be logging, and be blind in the
    one case that matters.

    gzip stores the uncompressed length in the last 4 bytes of the file (ISIZE),
    modulo 2^32. Shards are ~200MB so the modulo never bites, but a wrapped
    value would read as absurdly small -- the dangerous direction -- so it is
    sanity-checked against the compressed size and falls back to a conservative
    over-estimate rather than a permissive under-estimate.
    """
    try:
        stat = path.stat()
    except OSError:
        return 0
    if path.suffix != ".gz":
        return int(stat.st_size)
    try:
        with path.open("rb") as handle:
            handle.seek(-4, os.SEEK_END)
            isize = int.from_bytes(handle.read(4), "little")
    except Exception:
        isize = 0
    # A gzip member never expands, so uncompressed < compressed means ISIZE
    # wrapped (or the file is not what we think). Assume the worst plausible
    # ratio instead of trusting the small number.
    if isize < stat.st_size:
        return int(stat.st_size * _ASSUMED_GZIP_RATIO)
    return isize


# Only used when a gzip trailer cannot be trusted. Set well ABOVE the measured
# 38.7x so the fallback errs toward refusing a read, never toward admitting one
# that will not fit.
_ASSUMED_GZIP_RATIO = 50


def _coerce_price(value: Any) -> int | None:
    """American odds as an int. MLB's fetcher stores them as strings ("+410"),
    basketball's as ints, soccer's as floats -- normalise so a cross-sport
    consumer never has to care."""
    if value is None:
        return None
    text = str(value).strip().replace("+", "")
    if not text:
        return None
    try:
        return int(round(float(text)))
    except Exception:
        return None


def _coerce_line(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except Exception:
        return None


def _normalize(row: Mapping[str, Any], *, sport: str, date_str: str, captured_at: str) -> dict[str, Any] | None:
    bookmaker = str(row.get("bookmaker") or row.get("book") or "").strip().lower()
    market = str(row.get("market") or "").strip()
    if not bookmaker or not market:
        return None
    price = _coerce_price(row.get("price") if "price" in row else row.get("odds"))
    line = _coerce_line(row.get("line") if "line" in row else row.get("point"))
    # A row with neither a price nor a line records nothing about the market.
    if price is None and line is None:
        return None
    player = str(row.get("player_name") or row.get("player") or "").strip()
    # See QUOTE_FIELDS: this one stays None when the source has no book clock.
    book_updated_at = str(
        row.get("book_updated_at") or row.get("last_update") or row.get("snapshot_ts") or ""
    ).strip() or None
    out = {
        "captured_at": captured_at,
        "snapshot_ts": str(row.get("snapshot_ts") or row.get("last_update") or captured_at),
        "book_updated_at": book_updated_at,
        "sport": str(sport or "").strip().lower(),
        "date": str(date_str).strip(),
        "kind": str(row.get("kind") or ("prop" if player else "game")),
        "event_id": str(row.get("event_id") or "").strip() or None,
        "commence_time": str(row.get("commence_time") or "").strip() or None,
        "home_team": str(row.get("home_team") or "").strip() or None,
        "away_team": str(row.get("away_team") or "").strip() or None,
        "bookmaker": bookmaker,
        "market": market,
        "segment": str(row.get("segment") or "full").strip() or "full",
        "selection": str(row.get("selection") or row.get("side") or row.get("outcome_name") or "").strip() or None,
        "player_name": player or None,
        "line": line,
        "price": price,
    }
    return out


def _quote_key(row: Mapping[str, Any]) -> str:
    return "|".join(str(row.get(field) or "") for field in _KEY_FIELDS)


def _load_state(path: Path) -> dict[str, list[Any]]:
    try:
        if path.is_file():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return {str(key): list(value) for key, value in loaded.items() if isinstance(value, (list, tuple))}
    except Exception:
        pass
    return {}


def _load_state_for_update(path: Path) -> dict[str, list[Any]]:
    """`_load_state` for the WRITER, which must not read an unreadable file as an
    empty one in silence: an empty state re-appends every key it sees at an
    unchanged price and forgets the last-seen of every key it does not.

    [2026-11-04, lane book-quotes-state-reset, #759] Soccer state for 10-31 and
    11-01 held 1,783 of 58,622 and 4,071 of 35,252 shard keys, and 10-31's change
    log carried 37,563 unchanged re-appends in bursts, with no line saying why.
    Still returns {} -- the capture must go on -- but says so, and keeps the bytes
    beside the state as `<name>.unreadable` so the next one can be read.
    """
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as exc:
        print(f"[odds_book_quotes] BOOK_QUOTES_STATE_UNREADABLE path={path} error={type(exc).__name__}: {exc}", flush=True)
        return {}
    try:
        loaded = json.loads(raw)
        if isinstance(loaded, dict):
            return {str(key): list(value) for key, value in loaded.items() if isinstance(value, (list, tuple))}
        error = f"top-level {type(loaded).__name__}"
    except ValueError as exc:
        error = f"{type(exc).__name__}: {exc}"
    kept = path.with_name(path.name + ".unreadable")
    try:
        kept.write_bytes(raw)
    except OSError:
        kept = None
    print(f"[odds_book_quotes] BOOK_QUOTES_STATE_UNREADABLE path={path} bytes={len(raw)} error={error} kept={kept}",
          flush=True)
    return {}


def _write_state(path: Path, state: Mapping[str, Any]) -> None:
    # A temp name per WRITER, not one shared `<name>.tmp`: with a shared name a
    # second writer truncates and rewrites the inode the first has just renamed
    # into place, so readers parse half a file. [#759]
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and value != value


def _unchanged(previous: list[Any], current: list[Any]) -> bool:
    """`previous[:2] == current`, except that a NaN equals a NaN.

    [2026-11-04, lane book-quotes-state-reset, #760] The NBA and NHL fetchers
    hand moneylines `line: NaN`, and NaN never equals itself -- the state's comes
    from `json.loads`, the fetch's from the frame -- so every fetch re-appended
    every moneyline at an unchanged price: 16,206 of NHL 11-04's 39,289 rows.
    """
    if len(previous) < 2:
        return False
    return all(old == new or (_is_nan(old) and _is_nan(new)) for old, new in zip(previous[:2], current))


def quote_key(row: Mapping[str, Any]) -> str:
    """Public alias for the log's identity key, so consumers can join a grid
    cell back to `read_quote_last_seen()` without reaching into a private."""
    return _quote_key(row)


def read_quote_last_seen(sport: str, date_str: str) -> dict[str, str]:
    """`_quote_key` -> ISO timestamp we last OBSERVED that market.

    The companion to the change log. `book_age_seconds` and
    `capture_age_seconds` on a quote both answer "when did this price last
    MOVE"; this answers "when did we last look", and only the second one is a
    staleness measure. A market can be legitimately motionless for twelve hours
    and still be perfectly fresh.

    Empty for any date whose state file predates this (2-element entries), which
    is the correct degraded answer -- unknown, not zero, and callers must not
    read a missing entry as stale.
    """
    out: dict[str, str] = {}
    for key, value in _load_state(_state_path(sport, date_str)).items():
        if isinstance(value, (list, tuple)) and len(value) >= 3 and value[2]:
            out[str(key)] = str(value[2])
    return out


@contextmanager
def shard_append_lock(path: Path):
    """An exclusive, cross-process lock on ONE shard, held around every write.

    [2026-09-15, lane book-quotes-splice-repair, P2] refresh-worker both appends
    its own venue rows to a shard AND syncs web's copy into it
    (`artifact_publisher._pull_append_only_synced`), which rewrites the part of
    the file after the last synced offset. Without a shared lock an append
    landing between that read and its truncate would be lost. `flock` on a
    dotfile beside the shard: released by the kernel if the holder dies.
    `msvcrt.locking` stands in on Windows, where a local production host runs
    the same writers (#692). A lock that cannot be taken never stops the
    write -- losing the capture is worse.
    """
    target = Path(path)
    handle = None
    try:
        lock_path = target.with_name(f".{target.name}.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a+b")
        lock_file_exclusive(handle)
    except (OSError, ImportError):
        if handle is not None:
            handle.close()
        handle = None
    try:
        yield
    finally:
        if handle is not None:
            try:
                unlock_file(handle)
            except Exception:
                pass
            handle.close()


def _ends_without_newline(path: Path) -> bool:
    """True only for a non-empty file whose last byte is not a newline."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                return False
            handle.seek(-1, os.SEEK_END)
            return handle.read(1) != b"\n"
    except OSError:
        return False


def _is_json_object_bytes(line: bytes) -> bool:
    try:
        return isinstance(json.loads(line), dict)
    except Exception:
        return False


# path -> ((st_dev, st_ino), bytes already verified clean). Per process: the first
# publish of a shard scans it whole, later publishes scan only what was appended.
_SANITIZED_CLEAN_BYTES: dict[str, tuple[tuple[int, int], int]] = {}


def sanitize_book_quotes_shard(path: Path) -> dict[str, Any] | None:
    """Drop lines that are not JSON objects from a LOCAL shard before it is published.

    [2026-09-15, lane book-quotes-splice-repair] After web's copy was repaired,
    live-odds-worker kept republishing its own pre-repair copies of the day's
    shards, fragments included (`publisher=live-odds-worker`, 10 and 43 refused
    lines per publish). It never re-syncs a shard it already holds, so nothing
    else would ever clean them. Web's merge refuses such lines anyway and holds
    every intact row, so dropping them here loses nothing web would keep.

    Under `shard_append_lock`. Never raises. Returns None when already clean.
    """
    target = Path(path)
    key = str(target)
    try:
        with shard_append_lock(target):
            stat = target.stat()
            identity = (int(stat.st_dev), int(stat.st_ino))
            size = int(stat.st_size)
            prior = _SANITIZED_CLEAN_BYTES.get(key)
            start = prior[1] if prior and prior[0] == identity and prior[1] <= size else 0
            dirty = False
            with open(target, "rb") as handle:
                handle.seek(start)
                for raw in handle:
                    line = raw.rstrip(b"\r\n")
                    if line and not _is_json_object_bytes(line):
                        dirty = True
                        break
            if not dirty:
                if not _ends_without_newline(target):
                    _SANITIZED_CLEAN_BYTES[key] = (identity, size)
                return None
            import uuid

            temp = target.with_name(f"{target.name}.{os.getpid()}.{uuid.uuid4().hex}.sanitize")
            dropped = kept = 0
            try:
                with open(target, "rb") as source, open(temp, "wb") as out:
                    for raw in source:
                        line = raw.rstrip(b"\r\n")
                        if not line:
                            continue
                        if _is_json_object_bytes(line):
                            out.write(line + b"\n")
                            kept += 1
                        else:
                            dropped += 1
                os.replace(temp, target)
            finally:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
            after = target.stat()
            _SANITIZED_CLEAN_BYTES[key] = ((int(after.st_dev), int(after.st_ino)), int(after.st_size))
    except Exception as exc:
        print(f"[odds_book_quotes] BOOK_QUOTES_SANITIZE_FAILED path={target} error={type(exc).__name__}: {exc}", flush=True)
        return None
    print(
        f"[odds_book_quotes] BOOK_QUOTES_LOCAL_BAD_DROPPED path={target} dropped={dropped} kept={kept}"
        f" bytes_before={size} bytes_after={int(after.st_size)}",
        flush=True,
    )
    return {"path": str(target), "dropped": dropped, "kept": kept, "bytes_before": size, "bytes_after": int(after.st_size)}


# THE FETCH HEARTBEAT [2026-10-25, lane live-cell-scorecard, on LOAN from book-quotes-splice-repair; user "F0 only"
# via the coordinator 332cb014]. The change log above records when a price MOVED, and the state sidecar's last-seen
# slot records when we last LOOKED -- but only the latest look, overwritten every cycle. So "how old was our copy of
# Pinnacle when this order was placed" is unrecoverable afterwards, which is what a freshness rule (Test B, pre-
# registered 80ee76dd) needs. One compact line per fetch that observed anything: when, which events, which books
# answered, and which events Pinnacle answered for. Its OWN DIRECTORY, `tracking/book_quotes_heartbeat/`, not a
# sibling in `book_quotes/`: a dozen readers glob `book_quotes/*.jsonl` as quote shards, the hot-artifact allowlist
# among them (`artifact_publisher` "*_source/tracking/book_quotes/*.jsonl"), and none must see this. Local to the
# fleet disk (not published). Zero OddsAPI credits. Never raises into the refresh.
HEARTBEAT_DIRNAME = "book_quotes_heartbeat"


def heartbeat_path(sport: str, date_str: str) -> Path:
    return book_quotes_path(sport, date_str).parent.parent / HEARTBEAT_DIRNAME / f"{str(date_str).strip()}.jsonl"


_HEARTBEAT_OFFERED_LAST: dict[tuple[str, str, str], tuple[str, float]] = {}
_HEARTBEAT_OFFERED_REFRESH_SECONDS = 900.0


def heartbeat_markets_enabled() -> bool:
    """`SYNDICATE_HEARTBEAT_MARKETS=1` adds the `offered` map to each heartbeat line. Default OFF: absent means off."""
    return os.environ.get("SYNDICATE_HEARTBEAT_MARKETS", "").strip().lower() in ("1", "true", "on", "yes")


def _heartbeat_note(heartbeat: dict[str, Any], row: Mapping[str, Any]) -> None:
    event = str(row.get("event_id") or "")
    book = str(row.get("bookmaker") or "")
    market = str(row.get("market") or "")
    if event and book and market and isinstance(heartbeat.get("offered"), dict):
        # The quote log is change-only, so a market a book PULLED looks the same as one that did not move. This records,
        # per fetch, which market:segment each book still offered for each event: absent from a later fetch = closed.
        heartbeat["offered"].setdefault(event, {}).setdefault(book, set()).add(f"{market}:{row.get('segment') or 'full'}")
    if event:
        heartbeat["events"].add(event)
    if book:
        heartbeat["books"].add(book)
    if event and book == "pinnacle":
        heartbeat["pinnacle_events"].add(event)


def _append_heartbeat(*, sport: str, date_str: str, captured_at: str, heartbeat: Mapping[str, Any]) -> None:
    try:
        path = heartbeat_path(sport, date_str)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload: dict[str, Any] = {"captured_at": captured_at, "sport": sport, "date": date_str,
                                   "events": sorted(heartbeat["events"]), "books": sorted(heartbeat["books"]),
                                   "pinnacle_events": sorted(heartbeat["pinnacle_events"])}
        if isinstance(heartbeat.get("offered"), dict):
            # Size guard: an event is written only when its offered set changed or 15 minutes have passed; a fetch line
            # without an event in `offered` means "same as the last line that carried it".
            now_s = time.time()
            offered: dict[str, Any] = {}
            for e, bs in sorted(heartbeat["offered"].items()):
                body = {b: sorted(m) for b, m in sorted(bs.items())}
                sig = json.dumps(body, separators=(",", ":"), sort_keys=True)
                last = _HEARTBEAT_OFFERED_LAST.get((sport, date_str, e))
                if last is None or last[0] != sig or now_s - last[1] >= _HEARTBEAT_OFFERED_REFRESH_SECONDS:
                    offered[e] = body
                    _HEARTBEAT_OFFERED_LAST[(sport, date_str, e)] = (sig, now_s)
            payload["offered"] = offered
        line = json.dumps(payload, separators=(",", ":"))
        with shard_append_lock(path):
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
    except Exception as exc:
        print(f"[odds_book_quotes] HEARTBEAT_FAILED sport={sport} date={date_str} error={type(exc).__name__}: {exc}",
              flush=True)


def read_fetch_heartbeats(sport: str, date_str: str) -> list[dict[str, Any]]:
    """Every heartbeat line for one shard date, oldest first; [] when absent or unreadable (unknown, not stale)."""
    path = heartbeat_path(sport, date_str)
    out: list[dict[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    out.append(row)
    except OSError:
        return []
    return out


def append_book_quotes(
    *,
    sport: str,
    date_str: str,
    rows: Iterable[Mapping[str, Any]],
    captured_at: str,
    publish: bool = True,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Append every quote whose (line, price) differs from that key's last
    observation. Never raises: a quotes-log failure must not fail an odds
    refresh, exactly as the #207 diagnostic must not.

    `extra` stamps constant fields onto every row -- soccer's `league`, which is
    the one dimension a single `sport` slug cannot express, since all eight
    leagues share the `soccer_source` tree.
    """
    try:
        path = book_quotes_path(sport, date_str)
        path.parent.mkdir(parents=True, exist_ok=True)
        state_path = _state_path(sport, date_str)

        observations: list[tuple[str, dict[str, Any]]] = []
        seen_this_call: set[str] = set()
        heartbeat: dict[str, Any] = {"events": set(), "books": set(), "pinnacle_events": set()}
        if heartbeat_markets_enabled():
            heartbeat["offered"] = {}
        considered = 0
        for raw in rows or ():
            if not isinstance(raw, Mapping):
                continue
            considered += 1
            normalized = _normalize(raw, sport=sport, date_str=date_str, captured_at=captured_at)
            if normalized is None:
                continue
            for field, value in (extra or {}).items():
                normalized.setdefault(str(field), value)
            key = _quote_key(normalized)
            # Two books can legitimately post the same key twice in one payload
            # (alternate lines arrive as separate outcomes); keep the first.
            if key in seen_this_call:
                continue
            seen_this_call.add(key)
            _heartbeat_note(heartbeat, normalized)
            observations.append((key, normalized))
        observed = len(observations)

        appended: list[dict[str, Any]] = []
        torn = False
        state: dict[str, list[Any]] = {}
        if observed:
            # The state's load-compare-write runs under the SHARD's lock, so two
            # writers on one shard date take turns. [2026-11-04, lane
            # book-quotes-state-reset, #759] It used to load before and write after
            # with no lock: several processes write soccer's shard (the odds and
            # props fetches, the venue captures), the later write dropped the
            # earlier one's keys, and the shared temp name let a reader parse half
            # a file and start again from {} -- 10-31's state kept 1,783 of 58,622
            # keys. Nothing inside takes the lock again: flock on a second handle
            # to the same file would wait on itself.
            with shard_append_lock(path):
                state = _load_state_for_update(state_path)
                for key, normalized in observations:
                    previous = state.get(key) or []
                    current = [normalized.get("line"), normalized.get("price")]
                    # LAST-SEEN, third slot. This log is a CHANGE log by design: a price
                    # that has not moved writes no row, so the newest row for a key keeps
                    # its ORIGINAL `book_updated_at` and `captured_at`. Both age fields
                    # downstream are therefore "time since this price last MOVED", not
                    # "time since we last LOOKED" -- and nothing recorded the latter at
                    # all, so a stable market and a market we stopped observing were
                    # indistinguishable.
                    #
                    # That is what made the served board look 11.9h stale: measured
                    # 2026-08-08, all 100 MLB rows carried book ages inside a 1.2-minute
                    # window ~11.9h wide, growing with wall-clock across rebuilds of a
                    # 1.4-minute-old artifact. Not a capture outage -- the change log
                    # working exactly as specified, read as if it were a freshness clock.
                    #
                    # Kept as a third element rather than a dict so every existing
                    # 2-element state file still loads and compares correctly: the
                    # equality check below slices to the first two.
                    if _unchanged(previous, current):
                        state[key] = current + [captured_at]
                        continue
                    state[key] = current + [captured_at]
                    appended.append(normalized)

                if appended:
                    # A torn last line (a write cut by ENOSPC or a kill) has no
                    # newline, and appending straight after it glues the next intact
                    # row onto it: one unreadable line where there should be a bad
                    # line and a good one. 16 of the 20 lines left unreadable after
                    # the 2026-09-15 repair are that shape, all captured during
                    # refresh-worker's 09-13 ENOSPC outage. [lane book-quotes-splice-repair]
                    torn = _ends_without_newline(path)
                    try:  # record-only game clock on live rows (default off; NFL/NBA; no fetch, no credit)
                        from syndicate.features.shared.quote_game_clock import stamp_rows as _stamp_game_clock

                        _stamp_game_clock(str(sport or "").strip().lower(), appended)
                    except Exception:  # noqa: BLE001
                        pass
                    with path.open("a", encoding="utf-8") as handle:
                        if torn:
                            handle.write("\n")
                        for row in appended:
                            handle.write(json.dumps(row, separators=(",", ":")) + "\n")
                # Written whenever anything was OBSERVED, not only when something
                # changed. Previously this was inside `if appended`, so a refresh that
                # confirmed every price unchanged left no trace it had run -- which is
                # precisely the evidence needed to tell "stable" from "stopped looking".
                _write_state(state_path, state)
        if torn:
            print(f"[odds_book_quotes] BOOK_QUOTES_TORN_TAIL_TERMINATED path={path}", flush=True)
        if observed:
            _append_heartbeat(sport=sport, date_str=date_str, captured_at=captured_at, heartbeat=heartbeat)

        result = {
            "path": str(path),
            "considered": int(considered),
            "appended": int(len(appended)),
            # None when nothing was observed: the state is not read then, and 0
            # would read as a reset.
            "tracked_keys": int(len(state)) if observed else None,
            "books": sorted({str(row.get("bookmaker")) for row in appended}),
        }
        published = None
        if publish and appended:
            try:
                from syndicate.features.shared.artifact_publisher import publish_hot_artifact

                published = publish_hot_artifact(path)
            except Exception as exc:
                published = f"failed {type(exc).__name__}: {exc}"
        result["published"] = published
        print(f"[odds_book_quotes] {json.dumps(result, sort_keys=True)}", flush=True)
        return result
    except Exception as exc:
        print(f"[odds_book_quotes] FAILED sport={sport} date={date_str} error={type(exc).__name__}: {exc}", flush=True)
        return {"error": f"{type(exc).__name__}: {exc}", "appended": 0}


#: Sports whose OddsAPI PLAYER-PROP capture files `book_quotes` rows under a
#: DISPLAY label, and by Central KICKOFF date: `MARKET_STD_MAP` plus
#: `bucket_quote_rows_by_kickoff_date` in `scripts/fetch_nfl_oddsapi_props_local.py`
#: and its NCAAF twin. Other sports' shards are dated by the board, so nothing
#: here changes for them; their LABELS are below.
FOOTBALL_PROP_QUOTE_SPORTS = frozenset({"nfl", "ncaaf"})

#: NHL's OddsAPI prop capture (`syndicate/local_nhl_odds.collect_oddsapi_props`)
#: files `book_quotes` rows under the NHL grid CODE -- `POINTS`, `ASSISTS`,
#: `GOALS`, `SOG` -- not the canonical key. MEASURED on the fleet's NHL shard
#: 2026-11-01: all 10,700 prop rows, Pinnacle's included. It dates them by
#: Central kickoff, which is the board's date for an NHL slate, so NHL needs the
#: relabel and not `FOOTBALL_PROP_QUOTE_SPORTS`' kickoff bucketing.
NHL_PROP_QUOTE_SPORTS = frozenset({"nhl"})

_FOOTBALL_PROP_LABELS: dict[str, dict[str, str]] = {}


def book_quote_prop_market(sport: Any, market: Any) -> str:
    """The name `sport`'s `book_quotes` shard files a player-prop market under.

    TWO WRITERS, TWO VOCABULARIES, ONE SHARD. NFL's OddsAPI capture writes
    `Receptions`; the Kalshi join speaks the canonical key, `player_receptions`
    (`kalshi_board_join._board_key` canonicalises BOTH sides to pair them, which
    is why the match succeeds). `book_grid._instance_key` keys on the raw
    `market`, so a Kalshi price filed under the canonical key became its OWN
    one-book grid row instead of a cell in the sportsbook row for the same bet.

    MEASURED on production 2026-09-10 (web's NFL `book_quotes/2026-09-10.jsonl`):
    261 Kalshi prop rows, every one `player_receptions` or `player_pass_tds`,
    against 2,685 sportsbook rows under `Receptions` / `Passing TDs`. Each
    stranded Kalshi row priced its "fair" off its own two sides (EV = minus half
    the hold, the -0.9% on every row of the user's screenshot), and the NFL prop
    join refused it by name (`unsupported_markets {player_receptions: 66,
    player_pass_tds: 33}`), so it read NO SIM VIEW. Replaying the real
    `build_book_grid` over that shard with only this relabel applied, 15 of 15
    SF @ LAR Kalshi instances merged into their sportsbook rows.

    THE LABELS ARE THE NFL PROP JOIN'S OWN (`_NFL_PROP_MARKET_TO_STAT`), mapped
    back through `market_keys` -- the two authorities that already exist, rather
    than a third copy of the fetchers' `MARKET_STD_MAP`. A label `market_keys`
    cannot canonicalise (`Interceptions`, today) simply has no reverse entry and
    its market passes through unchanged, which is exactly today's behaviour.
    `tests/test_kalshi_book_quote_capture.py` pins this against both fetchers'
    maps, so the three cannot drift apart silently.

    NHL IS THE SAME DEFECT, FOUND BEFORE IT SHIPPED `[2026-11-01]`. Its shard
    files `POINTS`, while Kalshi's NHL props (registered the same day) would
    have arrived as `player_points`, one-book grid rows beside Pinnacle's. The
    labels are the NHL prop join's own codes (`prop_projections._MARKET_CODES`,
    which reads the book grid's `SOG` / `POINTS`), mapped through `market_keys`
    the same way. `tests/test_kalshi_nhl_venue_prices.py` pins them against the
    grid.
    """
    text = str(market or "").strip()
    key = str(sport or "").strip().lower()
    if not text or key not in FOOTBALL_PROP_QUOTE_SPORTS | NHL_PROP_QUOTE_SPORTS:
        return text
    labels = _FOOTBALL_PROP_LABELS.get(key)
    if labels is None:
        try:
            from syndicate.features.shared.market_keys import canonical_market_key

            if key in NHL_PROP_QUOTE_SPORTS:
                from syndicate.features.nhl.prop_projections import _MARKET_CODES

                pairs = [(odds_key, code) for odds_key, code in _MARKET_CODES.items()]
                pairs += [(code, code) for code in _MARKET_CODES.values()]
            else:
                from syndicate.features.nfl.props import _NFL_PROP_MARKET_TO_STAT

                pairs = [(label, label) for label in _NFL_PROP_MARKET_TO_STAT]
        except Exception:
            # Not cached: an import that failed once is retried on the next call
            # rather than disabling the relabel for the life of the process.
            return text
        labels = {}
        for spelling, label in pairs:
            canonical = canonical_market_key(key, spelling)
            if canonical and canonical != label:
                labels.setdefault(canonical, label)
        _FOOTBALL_PROP_LABELS[key] = labels
    return labels.get(text, text)


def quote_rows_from_kalshi_matches(
    matches: Iterable[Mapping[str, Any]],
    *,
    allow_game_lines: bool = False,
    sport: str | None = None,
) -> list[dict[str, Any]]:
    """Kalshi board-join matches -> quote rows. `#617`.

    WHY THIS EXISTS, and it is a measured gap rather than a tidiness one.

    `book_quotes` is fed from OddsAPI, and **OddsAPI carries GAME LINES ONLY for
    exchanges.** Measured on `mlb_source/tracking/book_quotes/2026-08-31.jsonl`
    -- 274,129 rows, 124.4 MB -- exchange quotes on game markets: **26,710**
    (kalshi 13,768, prophetx 5,605, novig 4,987, polymarket 2,350). Exchange
    quotes on PROP markets: **ZERO**.

    Kalshi does quote MLB props: 23 filled orders on 2026-08-31 carrying real
    `KXMLBHR-` / `KXMLBHIT-` / `KXMLBTB-` / `KXMLBHA-` contract tickers. Those
    prices reach the system only through the direct feed, and only into the
    VENUE-SCOPED books via `venue_scope(price_resolver=...)`. Nothing that reads
    `book_quotes` -- the board's price comparison, any dispersion measurement,
    any backtest -- can see them.

    **CONSEQUENCE, AND IT IS THE REASON THIS IS STEP ONE.** The prop-side value
    of price-shopping the exchanges cannot be MEASURED until the quotes are
    captured. On game markets, where both are present, adding exchanges to the
    comparison improves the best available price on 52.5% of 13,093 paired
    snapshots by a mean of 1.57pp. Whether props behave the same way is
    unmeasured and unmeasurable today. This makes it measurable; it does not
    change what the board ranks.

    BUILT FROM THE JOIN, NOT FROM THE RAW FEED, ON PURPOSE. A match already
    carries the identity `_match_key` paired on -- `board_event_id`, canonical
    `market`, `player_name`, the BOARD's signed `line`, `board_side`. Deriving a
    second identity here is exactly what `_match_key`'s own docstring says
    produced a CIN@SF contract priced at BAL@STL's number. One keying path.

    `kalshi_american` is Kalshi's own price already in American odds, which is
    what `_normalize` expects; rows without one are skipped rather than
    defaulted, because a quote with no price records nothing.

    ------------------------------------------------------------------
    PROPS ONLY, AND THIS IS A CORRECTNESS BOUND RATHER THAN A SCOPE CHOICE
    ------------------------------------------------------------------

    `_KEY_FIELDS` -- the dedup key `append_book_quotes` appends against -- is
    `(sport, kind, event_id, bookmaker, segment, market, selection, player_name,
    line)`. **There is no source or provenance field.** So a directly-captured
    Kalshi row and OddsAPI's copy of the same Kalshi market share a key, and
    `append_book_quotes` appends whenever `(line, price)` differs from that
    key's last observation. Two sources under one key do not merge; they
    ALTERNATE, and every alternation reads as a price change by "kalshi" that
    never happened -- corrupting movement, latest-price and dispersion for the
    one venue this was meant to illuminate.

    **MEASURED, which is what bounds the fix:** on
    `mlb_source/tracking/book_quotes/2026-08-31.jsonl` the existing Kalshi rows
    are **13,768 on GAME markets and 0 on PROP markets.** OddsAPI carries
    exchange game lines and no exchange props at all. So restricting this to
    props removes the collision COMPLETELY -- there is nothing to collide with
    -- while keeping the entire value, since props are the gap.

    It also preserves the invariant the drop in `book_grid.is_direct_feed_book`
    exists to protect (`[2026-08-25 user decision]`, one venue must have ONE
    price source): Kalshi's game prices keep coming from OddsAPI, its prop
    prices come from the direct feed, and no bet has two.

    **A provenance field alone does NOT lift this bound, and that is the trap.**
    `wnba-accuracy-assessment` shipped one for the Layer 1 board, and the stamp
    travels in `extra` -- which puts it on the ROW, not in the KEY. Verified:
    `QUOTE_SOURCE_FIELD not in _KEY_FIELDS`. So the alternation is unmitigated
    by the stamp existing. **The condition for relaxing this guard is pinned by
    `tests/test_direct_feed_provenance.py::test_the_source_stamp_is_NOT_in_the_dedup_key`,
    not by this paragraph** -- that test fails the moment `source` enters
    `_KEY_FIELDS`, which is exactly when a source check becomes safe. Prose
    relies on a reader believing it; a test fails if they are wrong.

    ------------------------------------------------------------------
    THE SHARD'S VOCABULARY AND THE GAME'S IDENTITY `[2026-09-10]`
    ------------------------------------------------------------------

    `sport` relabels a prop into the name that sport's shard already files it
    under (`book_quote_prop_market`), so the price lands in the SAME grid row as
    the sportsbooks' rather than beside it. `home_team` / `away_team` /
    `commence_time` ride through when the caller stamped them on the match
    (`_capture_kalshi_quotes` does, from the board rows): `book_grid` takes a
    grid row's identity from the rows it pivots, and without them every Kalshi
    row read `matchup ''` and fell back to the board date. Both are no-ops for a
    caller that passes neither, which was every call before this.
    """
    out: list[dict[str, Any]] = []
    for match in matches or ():
        if not isinstance(match, Mapping):
            continue
        price = match.get("kalshi_american")
        market = str(match.get("market") or "").strip()
        if price is None or not market:
            continue
        player = str(match.get("player_name") or "").strip()
        if not player and not allow_game_lines:
            # A game market. OddsAPI already writes Kalshi here, and a second
            # source under the same dedup key alternates rather than merges.
            continue
        if player:
            market = book_quote_prop_market(sport, market)
        out.append(
            {
                "bookmaker": "kalshi",
                "market": market,
                "price": price,
                "line": match.get("line"),
                "selection": match.get("board_side"),
                "player_name": player or None,
                "event_id": match.get("board_event_id"),
                "home_team": match.get("home_team"),
                "away_team": match.get("away_team"),
                "commence_time": match.get("commence_time"),
                # `prop` vs `game` is decided by the same rule `_normalize`
                # applies, stated here so a match with no player is not
                # silently reclassified if that default ever changes.
                "kind": "prop" if player else "game",
                # NO `venue_ticker`. It was here, documented as "the only field
                # that makes a row traceable back to a specific Kalshi market",
                # and it never persisted: `_normalize` builds a FIXED key set
                # and silently drops anything outside it. Measured on the first
                # real run -- 603 prop rows written, 0 carrying the field.
                #
                # The test that was supposed to protect it asserted on THIS
                # function's return value rather than on what reached disk, so
                # it passed the whole time. Removed rather than left as a
                # comment: a field named in a docstring and absent from the data
                # is worse than no field, because the next reader debugging a
                # bad quote will go looking for it.
                #
                # Persisting it would mean adding a key to `_normalize`, which
                # is a shared contract every writer shares. Worth doing if
                # traceability is wanted; not worth smuggling in here.
            }
        )
    return out


def quote_rows_from_polymarket_matches(
    matches: Iterable[Mapping[str, Any]],
    *,
    allow_game_lines: bool = False,
) -> list[dict[str, Any]]:
    """Polymarket board-join matches -> quote rows. The sibling of the Kalshi one.

    Same gap, same shape, same bound -- written next to
    `quote_rows_from_kalshi_matches` deliberately, because a reader asking "how
    does a venue match become a quote row" should find both answers in one place.
    Splitting them across modules is the second-owner drift this repo keeps
    paying for.

    BUILT FROM THE JOIN, NOT THE RAW FEED, for the reason the Kalshi builder
    states: a match already carries the identity the join paired on, and
    deriving a second identity here is what produced a CIN@SF contract priced at
    BAL@STL's number. `polymarket_american` is the venue's own price already in
    American odds; a row without one is skipped rather than defaulted, because a
    quote with no price records nothing.

    ------------------------------------------------------------------
    PROPS ONLY -- A CORRECTNESS BOUND, NOT A SCOPE CHOICE
    ------------------------------------------------------------------

    `_KEY_FIELDS` is `(sport, kind, event_id, bookmaker, segment, market,
    selection, player_name, line)` and **has no source field.** Verified
    2026-09-01 rather than assumed: `"source" in _KEY_FIELDS` is False. The
    provenance stamp added for the Layer 1 board travels in `extra`, which puts
    it on the ROW and not in the KEY -- so it does not separate these rows from
    OddsAPI's copy of the same market.

    Two sources under one key do not merge, they ALTERNATE, and every
    alternation reads as a price change by "polymarket" that never happened,
    corrupting movement, latest-price and dispersion for the one venue this
    exists to illuminate.

    MEASURED, and that is what bounds it. Existing polymarket rows in
    `book_quotes`, by `kind`:

        mlb  2026-08-31    2,350 game    0 prop   (lane mlb-accuracy-assessment)
        soccer 2026-08-31      0 exchange rows of any kind, in 35,672 rows
        wnba 2026-08-30        0 exchange rows of any kind, in 101,129 rows

    So OddsAPI carries exchange GAME lines where it carries exchanges at all, and
    exchange PROPS nowhere. Restricting to props removes the collision completely
    -- there is nothing to collide with -- while keeping the whole value, since
    props are the gap.

    It also preserves the invariant `book_grid`'s direct-feed refusal protects
    (`[2026-08-25 user decision]`, one venue must have ONE price source):
    Polymarket's game prices keep coming from OddsAPI, its prop prices from the
    direct feed, and no bet has two.

    **Relax this to a source check only when `source` is in `_KEY_FIELDS`** --
    not when it merely appears on the row, which is today's state. Until then
    the alternation returns the moment this covers a game market.
    """
    out: list[dict[str, Any]] = []
    for match in matches or ():
        if not isinstance(match, Mapping):
            continue
        price = match.get("polymarket_american")
        market = str(match.get("market") or "").strip()
        if price is None or not market:
            continue
        player = str(match.get("player_name") or "").strip()
        if not player and not allow_game_lines:
            # A game market: OddsAPI already writes polymarket here, and a
            # second source under the same dedup key alternates. See above.
            continue
        out.append(
            {
                "bookmaker": "polymarket",
                "market": market,
                "price": price,
                "line": match.get("line"),
                "selection": match.get("side"),
                "player_name": player or None,
                "event_id": match.get("event_id"),
                "kind": "prop" if player else "game",
                # NO `venue_ticker`. It WOULD be the only field making a row
                # traceable back to the specific Polymarket market that quoted
                # it -- and it cannot survive: `_normalize` builds a FIXED key
                # set and silently drops anything outside it.
                #
                # Measured 2026-09-01 on the Kalshi sibling, which shipped the
                # field and documented that exact value: 603 captured rows,
                # `venue_ticker` present on **0** of them. Emitting it here would
                # be the same dead field, documented as load-bearing.
                #
                # THE TRACEABILITY GAP IS REAL AND NOW AFFECTS BOTH VENUES. The
                # one-line fix is to add `venue_ticker` to `_normalize`'s
                # returned dict, which is a shared-artifact schema change and is
                # deliberately NOT taken here -- the Kalshi lane removed its
                # field rather than widen the schema, and diverging would leave
                # one venue traceable and the other not.
            }
        )
    return out


def quote_rows_from_oddsapi_events(
    events: Iterable[Mapping[str, Any]],
    *,
    market_map: Mapping[str, str] | None = None,
    segment: str = "full",
) -> list[dict[str, Any]]:
    """Flatten the standard OddsAPI `event -> bookmakers -> markets -> outcomes`
    nesting into quote rows, keeping EVERY book.

    Shared by the fetchers whose only book-handling code is a
    `_choose_bookmaker` that returns one book and drops the rest -- NFL props,
    NFL team odds and NCAAF props all carry a byte-identical copy of that
    function (#209 Class A). They keep their single-book CSV; this gives the
    quote log the other four-to-seven books the same paid-for response already
    contained.

    `market_map` restricts and renames markets (the caller's own canonical
    names); omit it to keep every market under its raw OddsAPI key.

    A market_map VALUE MAY BE `(segment, market_name)` INSTEAD OF A STRING
    (`#343`). That is how every sport other than MLB gets interval capture: the
    OddsAPI key already says which interval it is -- `totals_q1`, `h2h_1st_5_innings`
    -- so the segment is derivable per market rather than fixed per call, and
    `market_segments.segment_market_keys()` hands the caller exactly this shape.

    The `segment=` argument stays as the default for string-valued entries, so
    existing callers are unaffected. It is deliberately NOT the fallback for a
    tuple entry: a caller that requests `totals_q1` and then tags it `full`
    would show a first-quarter total as a full-game line, which is worse than
    never asking.
    """
    rows: list[dict[str, Any]] = []
    for event in events or ():
        if not isinstance(event, Mapping):
            continue
        home_team = str(event.get("home_team") or "").strip()
        away_team = str(event.get("away_team") or "").strip()
        event_id = str(event.get("id") or event.get("event_id") or "").strip() or None
        commence_time = event.get("commence_time")
        for bookmaker in (event.get("bookmakers") or []):
            if not isinstance(bookmaker, Mapping):
                continue
            book_key = str(bookmaker.get("key") or bookmaker.get("title") or "").strip()
            if not book_key:
                continue
            for market in (bookmaker.get("markets") or []):
                if not isinstance(market, Mapping):
                    continue
                raw_key = str(market.get("key") or "").strip()
                row_segment = segment
                if market_map is not None:
                    if raw_key not in market_map:
                        continue
                    mapped = market_map[raw_key]
                    if isinstance(mapped, (tuple, list)) and len(mapped) == 2:
                        row_segment = str(mapped[0] or "full")
                        market_name = str(mapped[1])
                    else:
                        market_name = str(mapped)
                else:
                    market_name = raw_key
                if not market_name:
                    continue
                for outcome in (market.get("outcomes") or []):
                    if not isinstance(outcome, Mapping):
                        continue
                    name = str(outcome.get("name") or "").strip()
                    description = str(outcome.get("description") or "").strip()
                    lowered = name.lower()
                    if lowered.startswith("over"):
                        selection = "over"
                    elif lowered.startswith("under"):
                        selection = "under"
                    elif home_team and name == home_team:
                        selection = "home"
                    elif away_team and name == away_team:
                        selection = "away"
                    else:
                        selection = lowered or None
                    # For player markets OddsAPI puts the player in
                    # `description` and the side in `name`; for team markets
                    # `description` is absent and `name` IS the team.
                    player = description if description and description not in {home_team, away_team} else ""
                    rows.append(
                        {
                            "kind": "prop" if player else "game",
                            "event_id": event_id,
                            "commence_time": commence_time,
                            "home_team": home_team or None,
                            "away_team": away_team or None,
                            "bookmaker": book_key,
                            "market": market_name,
                            "segment": row_segment,
                            "selection": selection,
                            "player_name": player or None,
                            "line": outcome.get("point"),
                            "price": outcome.get("price"),
                            "snapshot_ts": market.get("last_update") or bookmaker.get("last_update"),
                        }
                    )
    return rows


# #252. Identity-keyed cache for the parsed shard.
#
# This function had NO cache and exactly one caller -- quote_ref_for_bet, as its
# FIRST statement -- and that caller runs inside a `for row in rows:` loop at
# three sites in quote_enrichment.py. So every enriched row re-read and
# re-parsed the whole shard. MLB's is 90,155,656 bytes / ~122k rows, and a board
# build enriches ~200 candidates: ~200 complete materialisations of a 122k-dict
# list, per build. `_QUOTE_CACHE_KEY` in quote_enrichment.py has been declared
# and unused since #215 -- the original author anticipated exactly this.
#
# That is the mechanism behind refresh-worker's OOM curve: MLB's hydrated
# overview measured +2.9GB in 73s (2026-08-07) that never came back down.
# Nothing was retained -- hundreds of large short-lived allocations fragment
# pymalloc arenas and glibc does not return them to the OS, so `anon` ratchets
# and looks exactly like a leak. This is also why tracemalloc could never see
# it: each parse is freed before the next begins, so PEAK barely moves while
# RSS climbs (see handoff_refresh_worker_oom.md's methodology note).
#
# Keyed on (path, mtime_ns, size), not a TTL, so a rewritten or appended shard
# invalidates itself and a stale copy can never be served. The mtime-churn trap
# that defeated _JSONL_ROWS_CACHE for odds_events does NOT apply here: on
# refresh-worker this file is mutated only by the artifact pull, which runs
# before the board build, so the shard is stable for the whole build.
#
# BOUNDED BY BYTES, NOT BY ENTRY COUNT.
#
# This was `_BOOK_QUOTES_CACHE_MAX_ENTRIES = 2` -- "one live sport plus one".
# That is a COUNT bound on a value whose size varies by two orders of magnitude
# between sports, and the postmortem's rule for worker caches is explicit:
# "any worker cache gets a byte budget and an eviction log, never a bare entry
# count." `_MLB_CARDS_CONTEXT_CACHE_MAX_ENTRIES` was the same shape and stayed
# invisible for three weeks.
#
# WHY IT MATTERED. Two entries was sized on refresh-worker (4Gi). MEASURED
# 2026-08-08, live-odds-worker (2Gi) died with:
#
#     PEAK rss 1768MB against a 2048MB limit, lethal ~1548MB
#       pid=39  1004.7MB  run_live_odds_refresh_worker.py   <- the parent
#       pid=557  636.8MB  refresh_mlb_oddsapi.py            <- spawned refresh
#
# A read costs ~6.3x the shard's file size and is never returned to the OS
# (postmortem section 1.1d, reproduced independently 2026-08-08). Production's
# MLB shard is ~90MB, so ONE cached copy is ~570MB and two is ~1.14GB -- which
# is essentially the whole parent. On a 4Gi worker that is affordable; on a 2Gi
# service it leaves under 1GB for a subprocess that needs 640MB.
#
# WHAT EVICTION ACTUALLY BUYS, stated precisely because the obvious reading is
# wrong: freeing an entry does NOT return memory to the OS. It lets the next
# read REUSE those arenas instead of growing new ones, so the retained set
# plateaus at roughly one shard rather than two. The win is the plateau, not a
# reclaim -- do not expect RSS to drop when an eviction is logged.
#
# The budget is an ESTIMATE from file size, not sys.getsizeof: a shallow sizeof
# on a 122k-dict list undercounts badly, and the file size is already in the
# cache key, so this costs nothing.
_BOOK_QUOTES_CACHE: "OrderedDict[tuple[str, int, int], list[dict[str, Any]]]" = OrderedDict()

# Which key resolved each `quote_ref_for_bet` call, and how many rows it had to
# walk to find out. Counted PER CALL, never per row: the loop below runs ~122k
# times per candidate and an increment inside it would be part of the cost it is
# supposed to measure.
#
# The reason-split is the point, not the total. `event` is the cheap key;
# `teams` means the cheap key missed and every row fell through to alias
# resolution. A join can fail the same way silently (a null) or expensively (a
# full scan), and only the by-reason count distinguishes "the join is broken"
# from "the key is wrong" -- which is also what makes it a regression guard
# after any fix, not just a diagnostic before one.
_QUOTE_JOIN_STATS: dict[str, int] = {}


def reset_quote_join_stats() -> dict[str, int]:
    """Return the counts so far and start a fresh window."""
    snapshot = dict(_QUOTE_JOIN_STATS)
    _QUOTE_JOIN_STATS.clear()
    return snapshot


def _bump(key: str, amount: int = 1) -> None:
    _QUOTE_JOIN_STATS[key] = _QUOTE_JOIN_STATS.get(key, 0) + amount

# Measured multiplier from file bytes to resident bytes (6.3x, twice).
_BOOK_QUOTES_RSS_PER_FILE_BYTE = 6.3

# Sized for the SMALLEST container that runs this, not the largest -- 2Gi.
# Post-restart that service sits at ~426MB with the subprocess absent, and the
# MLB odds refresh needs ~640MB, so the parent must stay under roughly 900MB to
# survive it. That leaves ~500MB for this cache, which admits one MLB shard and
# evicts anything beyond it.
_BOOK_QUOTES_CACHE_MAX_RSS_BYTES = 500 * 1024 * 1024


def book_quotes_read_affordable(sport: str, date_str: str) -> tuple[bool, dict[str, Any]]:
    """Can THIS process afford to read this shard, or must the caller degrade?

    Measured 2026-08-10. `/api/board/book-grid` took 22.2s and returned 2.69MB,
    and web OOM-killed twice within ~60s of a call -- once on the user's own
    session, once on mine. The arithmetic is not close:

        web container                 2Gi
        WEB_CONCURRENCY               2 gunicorn workers, EACH with its own cache
        production MLB shard          ~90MB on disk
        resident cost                 x6.3 = ~570MB, never returned to the OS
        two workers holding one each  ~1.14GB
        + web baseline                ~426MB
                                      ~1.57GB   vs lethal ~1.55GB

    The existing 500MB budget is correct and was reasoned for live-odds-worker,
    which runs ONE process. Web runs `WEB_CONCURRENCY` of them, so the effective
    ceiling per process is that budget divided by the worker count -- and the
    eviction loop keeps `len > 1`, so one shard stays resident BETWEEN requests
    and the second caller lands on an already-loaded box.

    Returns (affordable, facts). `facts` is what the caller shows the user
    instead of dying: a degraded board that explains itself beats a 24-second
    outage every time someone opens the page. That is `CLAUDE.md`'s rule -- if
    data is missing at request time the correct behaviour is a degraded state,
    not an on-request backfill -- applied to "too expensive" as well as
    "absent".
    """
    path = resolve_book_quotes_path(sport, date_str)
    # LOGICAL, not on-disk. A compressed shard costs its UNCOMPRESSED size in
    # this projection -- see book_quotes_logical_bytes for why using st_size
    # here would silently disarm this guard.
    file_bytes = book_quotes_logical_bytes(path) if path.is_file() else 0
    try:
        workers = max(1, int(str(os.environ.get("WEB_CONCURRENCY") or "1").strip() or "1"))
    except ValueError:
        workers = 1
    per_process_budget = int(_BOOK_QUOTES_CACHE_MAX_RSS_BYTES / workers)
    projected = int(file_bytes * _BOOK_QUOTES_RSS_PER_FILE_BYTE)
    facts = {
        "shard_bytes": file_bytes,
        "projected_resident_bytes": projected,
        "per_process_budget_bytes": per_process_budget,
        "web_concurrency": workers,
        "multiplier": _BOOK_QUOTES_RSS_PER_FILE_BYTE,
    }
    # A shard already in cache costs nothing more to read -- refusing then would
    # degrade the board for no memory saved.
    cache_key = _book_quotes_cache_key(path)
    if cache_key is not None and cache_key in _BOOK_QUOTES_CACHE:
        facts["already_cached"] = True
        return True, facts
    affordable = projected <= per_process_budget
    if not affordable:
        print(
            f"[odds_book_quotes] BOOK_QUOTES_READ_REFUSED sport={sport} date={date_str} "
            f"shard_mb={file_bytes / (1024 * 1024):.1f} projected_mb={projected / (1024 * 1024):.1f} "
            f"budget_mb={per_process_budget / (1024 * 1024):.1f} web_concurrency={workers}",
            flush=True,
        )
    return affordable, facts


def _book_quotes_cache_estimated_bytes() -> int:
    """Estimated resident cost of everything currently cached.

    The third element of each key is the shard's file size, so this needs no
    measurement pass over the values.
    """
    return int(sum(key[2] for key in _BOOK_QUOTES_CACHE) * _BOOK_QUOTES_RSS_PER_FILE_BYTE)


def _evict_book_quotes_over_budget() -> None:
    """Evict least-recently-used until the estimate is within budget.

    Logged, per the same rule: a cache that evicts silently cannot be
    distinguished from one that is simply never hit, and "is the cache
    working?" then has no answer short of a heap dump.
    """
    while len(_BOOK_QUOTES_CACHE) > 1 and _book_quotes_cache_estimated_bytes() > _BOOK_QUOTES_CACHE_MAX_RSS_BYTES:
        evicted_key, _ = _BOOK_QUOTES_CACHE.popitem(last=False)
        print(
            "[odds_book_quotes] CACHE_EVICT "
            + json.dumps(
                {
                    "evicted_path": str(evicted_key[0]),
                    "evicted_file_bytes": int(evicted_key[2]),
                    "entries_after": len(_BOOK_QUOTES_CACHE),
                    "estimated_rss_mb_after": round(_book_quotes_cache_estimated_bytes() / (1024 * 1024), 1),
                    "budget_mb": round(_BOOK_QUOTES_CACHE_MAX_RSS_BYTES / (1024 * 1024), 1),
                },
                sort_keys=True,
            ),
            flush=True,
        )


def _book_quotes_cache_key(path: Path) -> tuple[str, int, int] | None:
    """(path, mtime_ns, LOGICAL bytes).

    The third element is consumed by `_book_quotes_cache_estimated_bytes` as a
    resident-cost proxy, so it has to be the uncompressed size for the same
    reason the affordability guard does -- a `.gz` entry keyed by its on-disk
    size would let the cache hold ~39x what its budget believes, and the
    eviction loop would never fire.

    Identity is still (path, mtime, size): a `.gz` and its plain original are
    different paths, so a compaction can never serve a stale entry under the
    new name.
    """
    try:
        stat = path.stat()
    except Exception:
        return None
    return (str(path), stat.st_mtime_ns, book_quotes_logical_bytes(path))


# UNREADABLE LINES, COUNTED  [2026-09-15, lane book-quotes-splice-repair, P0].
# Both readers skipped a line that fails `json.loads` with a bare `continue`, so
# the headless fragments a byte-offset tail pull splices into these shards (29 in
# web's mlb 09-03, 190 in soccer 09-13) were invisible to every reader and every
# instrument. One line per shard when its bad count CHANGES in this process --
# the baseline and the verify instrument for the repair, without a line per read.
_BAD_LINES_REPORTED: dict[str, int] = {}


def _report_bad_lines(path: Path, bad: int, lines: int) -> None:
    if bad <= 0:
        return
    key = str(path)
    if _BAD_LINES_REPORTED.get(key) == bad:
        return
    _BAD_LINES_REPORTED[key] = bad
    if len(_BAD_LINES_REPORTED) > 512:
        _BAD_LINES_REPORTED.clear()
        _BAD_LINES_REPORTED[key] = bad
    print(
        f"[odds_book_quotes] BOOK_QUOTES_BAD_LINES sport={path.parent.parent.parent.name.removesuffix('_source')}"
        f" shard={path.name} bad={bad} lines={lines}",
        flush=True,
    )


def iter_book_quotes(sport: str, date_str: str) -> Iterator[dict[str, Any]]:
    """Stream a shard's rows one at a time. NOT cached, by design (`#331`).

    `read_book_quotes` returns -- and caches -- the whole list, which is right
    for callers that scan a shard repeatedly inside one request. It is wrong for
    the book-grid pivot: that reads a shard ONCE per tick, and holding 478,782
    parsed dicts (measured 2026-08-09, MLB) costs ~1.3GB that the cache then
    keeps alive afterwards.

    Yielding leaves peak memory to whatever the CONSUMER retains, so pairing
    this with `freshest_rows_for_grid` bounds the pivot by market count instead
    of by quote-event count.

    Partial reads are not swallowed. A transient IO error mid-file raises here
    rather than silently ending the iteration, because a short read that looks
    like a complete one would make a truncated board indistinguishable from a
    quiet one -- the same failure `read_book_quotes` avoids by not caching a
    partial result.
    """
    path = resolve_book_quotes_path(sport, date_str)
    if not path.is_file():
        return
    lines = bad = 0
    with _open_book_quotes_text(path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            lines += 1
            try:
                parsed = json.loads(line)
            except Exception:
                bad += 1
                continue
            if isinstance(parsed, dict):
                yield parsed
            else:
                bad += 1
    _report_bad_lines(path, bad, lines)


def read_book_quotes(sport: str, date_str: str) -> list[dict[str, Any]]:
    """Every parsed row of a sport/date book-quotes shard.

    Returns the CACHED list itself, not a copy: a defensive copy of 122k dicts
    per call would reintroduce most of the allocation cost this cache exists to
    remove. Every caller in the tree treats these rows as read-only (they filter
    and `dict(...)` the few they keep), which is the contract that makes that
    safe -- do not mutate the returned rows in place.
    """
    path = resolve_book_quotes_path(sport, date_str)
    cache_key = _book_quotes_cache_key(path)
    if cache_key is not None:
        cached = _BOOK_QUOTES_CACHE.get(cache_key)
        if cached is not None:
            _BOOK_QUOTES_CACHE.move_to_end(cache_key)
            return cached

    rows: list[dict[str, Any]] = []
    try:
        if not path.is_file():
            return rows
        lines = bad = 0
        with _open_book_quotes_text(path) as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                lines += 1
                try:
                    parsed = json.loads(line)
                except Exception:
                    bad += 1
                    continue
                if isinstance(parsed, dict):
                    rows.append(parsed)
                else:
                    bad += 1
        _report_bad_lines(path, bad, lines)
    except Exception:
        # Deliberately NOT cached: a partial read from a transient IO error must
        # not become the answer every subsequent caller gets until the file
        # changes again.
        return rows

    if cache_key is not None:
        # Re-stat and only cache when the file has not changed underneath the
        # read. An append during parsing would otherwise be cached under the
        # pre-read identity and served as complete until the NEXT change.
        if _book_quotes_cache_key(path) == cache_key:
            _BOOK_QUOTES_CACHE[cache_key] = rows
            _BOOK_QUOTES_CACHE.move_to_end(cache_key)
            # Never evicts the entry just inserted (the loop keeps at least one):
            # a shard larger than the whole budget must still be served from
            # cache for the duration of THIS build, or we reintroduce the
            # per-row re-read that #252 exists to stop.
            _evict_book_quotes_over_budget()
    return rows


# `#435`. THE SHARD IS APPEND-ONLY AND 92.4% OF IT IS SUPERSEDED.
#
# `book_quotes/<date>.jsonl` gains a row per quote OBSERVATION and grows all day.
# Measured from production `CACHE_EVICT` records, MLB 2026-08-14:
#
#     89.9 -> 108.8 -> 133.2 -> 165.2 -> 184.5 MB, then 2.2 MB next morning
#
# At 6.3x file bytes resident, the 184.5MB end-of-day shard is ~1,162MB for ONE
# cache entry against a 500MB budget -- which is the whole OOM. Measured on the
# 207MB 2026-08-09 shard: 478,782 rows collapse to 36,424 distinct quote keys,
# a **13.1x** shrink.
#
# WHY REDUCING IS SAFE, established before this was written rather than after:
# `build_book_grid` ALREADY keeps only the freshest row per key
# (`book_grid.py:156` and `:225`), and its reduce key --
# `_INSTANCE_FIELDS + line + bookmaker + selection` -- is exactly the field set
# in `_KEY_FIELDS`. Feeding it latest-per-key rows therefore produces an
# identical grid, which `test_reduced_rows_produce_an_identical_grid` pins
# against a real shard rather than a fixture.
#
# THIS DOES NOT DELETE HISTORY. `read_book_quotes` and `iter_book_quotes` are
# unchanged and still see every observation. The superseded rows ARE the opening
# prices and line movement that CLV depends on; this is a reader for the
# LOOKUP path, which only ever wanted the current price.
_BOOK_QUOTES_LATEST_CACHE: "OrderedDict[tuple[str, int, int], list[dict[str, Any]]]" = OrderedDict()

# Estimated resident bytes per REDUCED row. Deliberately not derived from
# `_BOOK_QUOTES_RSS_PER_FILE_BYTE`: that constant is per FILE BYTE, and the
# whole point here is that file bytes and retained rows are not proportional --
# 92.4% of the file does not survive the reduce. Sized from the 2026-08-15
# production census: 614,024 x 400B dicts plus ~22 small objects each, i.e.
# ~2.6KB resident per row all-in. Revise it with a measurement, not a guess.
_BOOK_QUOTES_LATEST_RSS_PER_ROW_BYTES = 2600

_BOOK_QUOTES_LATEST_MAX_RSS_BYTES = 250 * 1024 * 1024


def _latest_observed_at(row: Mapping[str, Any]) -> str:
    """The grid's freshness precedence, not `closing_quotes`'.

    `book_grid._observed_at` prefers `book_updated_at`; `closing_quotes` uses
    `snapshot_ts`/`captured_at` only. They disagree, and picking the wrong one
    would select a different row than the grid would have -- silently, and only
    for books that report their own update time.
    """
    return str(
        row.get("book_updated_at") or row.get("snapshot_ts") or row.get("captured_at") or ""
    )


def _evict_latest_cache_over_budget() -> None:
    """Evict LRU until inside budget -- INCLUDING the last entry.

    `_evict_book_quotes_over_budget` stops at `len > 1`, so a single shard
    larger than the whole budget can never be evicted; at 184.5MB that was one
    entry pinning ~1,162MB indefinitely. That floor exists there to avoid
    re-reading a huge file mid-build. It is not needed here: a reduced shard is
    ~13x smaller, so re-reading one is cheap, and the budget is the thing that
    has to hold.
    """
    while _BOOK_QUOTES_LATEST_CACHE:
        estimated = sum(len(rows) for rows in _BOOK_QUOTES_LATEST_CACHE.values()) * _BOOK_QUOTES_LATEST_RSS_PER_ROW_BYTES
        if estimated <= _BOOK_QUOTES_LATEST_MAX_RSS_BYTES:
            return
        evicted_key, evicted_rows = _BOOK_QUOTES_LATEST_CACHE.popitem(last=False)
        print(
            "[odds_book_quotes] LATEST_CACHE_EVICT "
            + json.dumps(
                {
                    "evicted_path": str(evicted_key[0]),
                    "evicted_rows": len(evicted_rows),
                    "entries_after": len(_BOOK_QUOTES_LATEST_CACHE),
                    "budget_mb": round(_BOOK_QUOTES_LATEST_MAX_RSS_BYTES / (1024 * 1024), 1),
                },
                sort_keys=True,
            ),
            flush=True,
        )


def reduce_to_latest_per_key(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Keep only the freshest observation of each quote key.

    Separated from the reader so the equality test can drive it over the same
    rows the unreduced path sees.
    """
    freshest: dict[str, dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        key = _quote_key(row)
        current = freshest.get(key)
        # `>=` not `>`, matching `book_grid`: on equal stamps the LAST row wins,
        # which is the later line in an append-only file.
        if current is None or _latest_observed_at(row) >= _latest_observed_at(current):
            freshest[key] = row if isinstance(row, dict) else dict(row)
    return list(freshest.values())


# WHAT THE LATEST CACHE COSTS, counted  [2026-09-18, lane board-build-stage-slowdown].
# `LATEST_CACHE_EVICT` per board build rose from ~5 to ~20 between 09-15 and
# 09-18. The budget holds ~9 reduced shards, 15-20 are in play, and each MISS
# re-streams the WHOLE append-only shard (60-70 MB for soccer 09-19 and 09-20),
# not the ~25k reduced rows the eviction line reports. A shard that is
# tail-synced mid-build also misses, because the key carries its mtime. So an
# eviction count says nothing about what the misses cost. These counters do,
# per process, until `take_latest_cache_stats` reads and resets them.
# Instrument only: no read, cache or eviction decision changes.
_LATEST_CACHE_STATS: dict[str, Any] = {}


def _latest_stats_reset() -> None:
    _LATEST_CACHE_STATS.clear()
    _LATEST_CACHE_STATS.update(
        hits=0, misses=0, raw_rows=0, reduced_rows=0, miss_cpu_s=0.0, miss_wall_s=0.0,
        by_sport={}, since=time.monotonic(),
    )


_latest_stats_reset()


def take_latest_cache_stats() -> dict[str, Any]:
    """The LATEST-cache counters since the last call, then reset.

    `miss_cpu_s` is the calling thread's CPU (`time.thread_time`) spent
    streaming and reducing on a miss, so other threads sharing the GIL do not
    inflate it. `miss_wall_s` is the wall time of the same reads. `since_s` is
    the window the counts cover. `by_sport` splits misses and raw rows.
    """
    snapshot = dict(_LATEST_CACHE_STATS)
    snapshot["by_sport"] = {k: dict(v) for k, v in (_LATEST_CACHE_STATS.get("by_sport") or {}).items()}
    snapshot["since_s"] = round(time.monotonic() - float(snapshot.pop("since", time.monotonic())), 1)
    snapshot["miss_cpu_s"] = round(float(snapshot.get("miss_cpu_s") or 0.0), 2)
    snapshot["miss_wall_s"] = round(float(snapshot.get("miss_wall_s") or 0.0), 2)
    _latest_stats_reset()
    return snapshot


def read_book_quotes_latest(sport: str, date_str: str) -> list[dict[str, Any]]:
    """Latest-per-key rows for a sport/date shard, STREAMED then cached.

    The peak matters as much as the plateau. This reduces as it streams
    (`iter_book_quotes`), so the whole-file list never materialises -- the
    ~1,162MB transient that `read_book_quotes` creates for one end-of-day MLB
    shard simply does not happen, whether or not the result is cached.

    Returns the cached list itself, not a copy, on the same read-only contract
    `read_book_quotes` documents.
    """
    path = resolve_book_quotes_path(sport, date_str)
    cache_key = _book_quotes_cache_key(path)
    if cache_key is not None:
        cached = _BOOK_QUOTES_LATEST_CACHE.get(cache_key)
        if cached is not None:
            _BOOK_QUOTES_LATEST_CACHE.move_to_end(cache_key)
            _LATEST_CACHE_STATS["hits"] += 1
            return cached

    streamed = [0]

    def _counted(rows_in: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        for row in rows_in:
            streamed[0] += 1
            yield row

    cpu_started, wall_started = time.thread_time(), time.monotonic()
    try:
        rows = reduce_to_latest_per_key(_counted(iter_book_quotes(sport, date_str)))
    except Exception:
        # Same rule as `read_book_quotes`: a partial read from a transient IO
        # error must never be cached and served as complete.
        return []
    finally:
        _LATEST_CACHE_STATS["misses"] += 1
        _LATEST_CACHE_STATS["raw_rows"] += streamed[0]
        _LATEST_CACHE_STATS["miss_cpu_s"] += time.thread_time() - cpu_started
        _LATEST_CACHE_STATS["miss_wall_s"] += time.monotonic() - wall_started
        per_sport = _LATEST_CACHE_STATS["by_sport"].setdefault(str(sport or ""), {"misses": 0, "raw_rows": 0})
        per_sport["misses"] += 1
        per_sport["raw_rows"] += streamed[0]
    _LATEST_CACHE_STATS["reduced_rows"] += len(rows)

    if cache_key is not None and _book_quotes_cache_key(path) == cache_key:
        _BOOK_QUOTES_LATEST_CACHE[cache_key] = rows
        _BOOK_QUOTES_LATEST_CACHE.move_to_end(cache_key)
        _evict_latest_cache_over_budget()
    return rows


CLOSING_BOOK_CLOCK_ENV = "SYNDICATE_CLOSING_QUOTES_BOOK_CLOCK"


def _closing_clock_epoch(value: Any) -> float | None:
    """A quote time as epoch seconds; `...Z`, `+00:00` and space-separated forms all read the same. None if unparseable."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        from datetime import datetime, timezone
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


def closing_quotes(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The last observation of each quote key strictly before its own
    commence_time -- the textbook closing line, as a lookup rather than the
    transition-stamp inference `odds_refresh_tracking` has to make.

    Rows whose commence_time is missing or unparseable are skipped rather than
    guessed at: #82's rule, and the reason the existing stamp deliberately
    leaves closing_line unset instead of recording an in-play number.

    DEFAULT behaviour compares `snapshot_ts` as TEXT. Measured 2026-12-24 (evaluation owner): on fleet
    `closing_lines_<date>.csv` 12-15..12-22, 27.5% of NBA rows carry a `book_updated_at` after the scheduled start, so a
    book's in-play re-price can ride in on a pregame `snapshot_ts`. With `SYNDICATE_CLOSING_QUOTES_BOOK_CLOCK=on` a row
    is also refused when its parsed `book_updated_at` is at or after the start (`captured_at` is not checked, since
    a pregame price may legitimately be re-captured after the start). Only the portfolio `avg_clv` display and the NBA /
    WNBA tick fallback read the result, so this is DEFAULT OFF and listed for the 01-05 window.
    """
    book_clock = str(os.environ.get(CLOSING_BOOK_CLOCK_ENV) or "").strip().lower() in {"1", "true", "on", "yes"}
    best: dict[str, dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        commence = str(row.get("commence_time") or "").strip()
        observed = str(row.get("snapshot_ts") or row.get("captured_at") or "").strip()
        if not commence or not observed:
            continue
        if observed >= commence:
            continue
        if book_clock:
            start, booked = _closing_clock_epoch(commence), _closing_clock_epoch(row.get("book_updated_at"))
            if start is not None and booked is not None and booked >= start:
                continue
        key = _quote_key(row)
        previous = best.get(key)
        if previous is None or observed > str(previous.get("snapshot_ts") or previous.get("captured_at") or ""):
            best[key] = dict(row)
    return best


def best_price_by_market(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """Best available American price per (event, market, segment, selection,
    player, line), across books -- the join #206 wanted for re-grading and could
    not do while only one book survived capture.

    "Best" is the highest payout for the bettor: for positive American odds the
    larger number, for negative the one closer to zero. Comparing raw ints gets
    that right in both cases, which is the one thing worth stating explicitly
    since it looks like it should need a branch.
    """
    best: dict[str, dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping):
            continue
        price = row.get("price")
        if price is None:
            continue
        key = "|".join(
            str(row.get(field) or "")
            for field in ("sport", "kind", "event_id", "segment", "market", "selection", "player_name", "line")
        )
        previous = best.get(key)
        if previous is None or int(price) > int(previous.get("price") or -10**9):
            best[key] = dict(row)
    return best


def market_key_for_quote(row: Mapping[str, Any]) -> str:
    """The cross-book identity of a market: everything except which book quoted
    it. Same key `best_price_by_market` groups on, exposed so callers can look a
    market up without reimplementing (and drifting from) the field list."""
    return "|".join(
        str(row.get(field) or "")
        for field in ("sport", "kind", "event_id", "segment", "market", "selection", "player_name", "line")
    )


def _age_seconds(timestamp: Any, *, now: datetime) -> int | None:
    text = str(timestamp or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return max(0, int((now - parsed).total_seconds()))


def _implied_probability(price: int) -> float:
    return (100.0 / (price + 100.0)) if price > 0 else (abs(price) / (abs(price) + 100.0))


# Both sides of a book's own market must be observed within this window to be
# de-vigged together. Generous enough for a quiet pregame market, far tighter
# than the hours that separate a stale leg from a live one.
_FAIR_PAIR_TOLERANCE_S = 600.0
# Below this the "market" contains a dead leg rather than an opportunity.
_IMPLAUSIBLE_HOLD_PCT = -5.0


def _epoch_seconds(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _line_value(row: Mapping[str, Any]) -> float | None:
    try:
        value = float(row.get("line"))
    except (TypeError, ValueError):
        return None
    return None if value != value else value  # NaN is written for line-less markets


# FIELDS WHOSE VALUE IS FOLDED BEFORE IT IDENTIFIES A MARKET INSTANCE.
_FOLDED_IDENTITY_FIELDS = frozenset({"player_name"})

# MEMOISED, AND THE CACHE IS NOT AN OPTIMISATION -- IT IS WHAT MAKES THE FOLD
# AFFORDABLE ON THE WORKER.
#
# MEASURED before it existed, 50,000 synthetic quote rows through the real
# `build_book_grid` on this machine:
#
#     _instance_key   folded 1.751s   raw 0.063s   -- 27x, +1.687s
#     whole build     3.23s            -- the fold was 52% of it
#
# `normalize_person` does an NFKD pass, a per-character generator and a regex
# sub, and the grid calls it once per row per identity on a hot path that a
# production day feeds ~274,000 rows. `#372` is this repo's precedent for
# stalling a whole build with per-row work, and the refresh-worker runs at
# ~86% of its ceiling.
#
# The working set is TINY -- 304 distinct player names over 1,866 production
# prop rows -- so a plain dict hit answers almost every call.
#
# CLEAR-ON-FULL rather than an LRU: an LRU's bookkeeping costs more than the
# miss it saves at this hit rate, and the cap exists only to bound memory
# against an unbounded stream of junk names, not to manage a working set that
# never approaches it. Keyed on the RAW string, so it cannot mask a spelling.
_FOLD_CACHE: dict[str, str] = {}
_FOLD_CACHE_MAX = 32768


def fold_market_identity_term(field: str, value: Any) -> str:
    """One term of a market-instance identity, folded. THE ONLY IMPLEMENTATION.

    **THE RAW PLAYER NAME SPLIT ONE BET INTO TWO MARKET INSTANCES.** Two feeds
    spell one player differently and both write `book_quotes` -- OddsAPI's books
    carry `Julio Rodriguez`, the Kalshi direct feed carries `Julio Rodríguez`
    (`kalshi_board_join` matches the contract on `normalize_person`, so the
    match succeeds, then stamps the match with the VENUE's raw spelling, which
    `quote_rows_from_kalshi_matches` writes through verbatim). Keyed raw, those
    are two instances: the prices never meet in one `book_prices` and the board
    offers both as separately stakeable rows for the same bet.

    Measured on production 2026-09-06 (artifact `written_at 14:44:08Z`, 1,996
    MLB shortlist rows): 25 `_row_key` collisions, **all 25 a diacritic pair**;
    37 kalshi-only prop rows, **37/37 accented**, against **0 of 1,826**
    ascii-named ones. On **16 of the 25** the stranded price BEAT the other
    row's `best_any_book` -- median +6.92% payout, max +23.41%.

    **IT LIVES HERE, AND EVERY IDENTITY CALLS IT.** `book_grid._INSTANCE_FIELDS`
    already carried the warning that it and `market_sides_for_quote`'s base
    tuple must not disagree, "or sides land in different grid rows and the grid
    silently under-reports book coverage" -- which is exactly what folding only
    one of them produced when this fix was first written: the grid merged to one
    row and the Kalshi price was dropped on the floor. One function, called by
    all of them, is the only shape that cannot drift.

    **`_KEY_FIELDS` IS DELIBERATELY NOT FOLDED.** That is the dedup key an
    APPEND-ONLY change log is written against -- see
    `quote_rows_from_kalshi_matches` on what a key collision does there -- and
    `layer2_shortlist._classify_stale_row` guards on its exact field ORDER. The
    log keeps every spelling it was told; the folding belongs at the identities
    that COMPARE, which is what this is.
    """
    if field not in _FOLDED_IDENTITY_FIELDS:
        return str(value or "")
    raw = str(value or "")
    cached = _FOLD_CACHE.get(raw)
    if cached is not None:
        return cached
    # Imported inside the call: `kalshi_board_join` owns the normaliser and this
    # module is imported very early. A private copy here is the drift this repo
    # has already paid for -- two normalisers disagreeing on one name. The cache
    # above makes this a cold-path lookup rather than a per-row one.
    from syndicate.features.shared.kalshi_board_join import normalize_person

    folded = normalize_person(raw)
    if len(_FOLD_CACHE) >= _FOLD_CACHE_MAX:
        _FOLD_CACHE.clear()
    _FOLD_CACHE[raw] = folded
    return folded


def market_sides_for_quote(
    rows: Iterable[Mapping[str, Any]], chosen: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Every side of the ONE market `chosen` belongs to (#238).

    Needed because a fair (no-vig) probability cannot be derived from one side.
    `market_key_for_quote` deliberately includes `selection`, so over and under
    are different keys; this is its counterpart -- same market instance, all
    sides.

    The line rule is where this gets got wrong, and it is not a detail:
      - over/under share a line (both sit on 8.5);
      - spreads are SIGNED per side, so home -1.5 pairs with away **+1.5**.
        Pairing on an equal line manufactured 716 "arbitrages" out of bets that
        are not opposite sides of anything (measured 2026-08-06);
      - h2h has no line at all, and its 3-way form has a draw leg that must be
        included or the sides sum to less than a market and the "fair" price is
        wrong in the bettor's favour -- the most dangerous direction.
    """
    # FOLDED, and it must stay in lockstep with `book_grid._instance_key` --
    # they are the same identity asked twice, and `_INSTANCE_FIELDS` carries the
    # standing warning about what their disagreeing costs.
    base = tuple(
        fold_market_identity_term(field, chosen.get(field))
        if field in _FOLDED_IDENTITY_FIELDS
        else str(chosen.get(field) or "")
        for field in ("sport", "kind", "event_id", "segment", "market", "player_name")
    )
    chosen_line = _line_value(chosen)
    chosen_selection = str(chosen.get("selection") or "").strip().lower()
    sides: list[dict[str, Any]] = []
    for row in rows or ():
        if not isinstance(row, Mapping) or row.get("price") is None:
            continue
        # Same call-count guard as `book_grid._instance_key`: this runs once per
        # row per anchor, the innermost loop in the whole pivot.
        if tuple(
            fold_market_identity_term(field, row.get(field))
            if field in _FOLDED_IDENTITY_FIELDS
            else str(row.get(field) or "")
            for field in ("sport", "kind", "event_id", "segment", "market", "player_name")
        ) != base:
            continue
        line = _line_value(row)
        if chosen_line is None:
            if line is not None:
                continue
        elif line is None:
            continue
        else:
            expected = _expected_line_for_side(
                chosen_line, chosen_selection, str(row.get("selection") or "").strip().lower()
            )
            if expected is None or abs(line - expected) > 1e-9:
                continue
        sides.append(dict(row))
    return sides


# Sides whose handicap MIRRORS. Everything else (over/under, and any pairing we
# have not measured) shares one line.
_MIRRORED_SIDES = frozenset({"away", "home"})


def _expected_line_for_side(
    chosen_line: float, chosen_selection: str, selection: str
) -> float | None:
    """The line `selection` must sit on to belong to `chosen`'s market instance.

    #262. The previous rule accepted "the same line OR its mirror" without
    checking WHICH SIDE was on which. For an anchor of `away +1.5` that admits
    all four of {away +1.5, home -1.5, away -1.5, home +1.5} -- but those are
    TWO different markets, and the caller then keeps one quote per (book, side)
    across both of them.

    Measured on production 2026-08-07 (`spreads_alt`, first5, one row):

        betmgm     away -1.5 (+210)   home +1.5 (-295)
        betrivers  away +1.5 (-240)   home -1.5 (+180)

    so `best.away` ranked a -1.5 bet against a +1.5 bet as if interchangeable,
    and the no-vig fair value derived from those sides was computed across two
    markets. The docstring above already said "spreads are SIGNED per side"; the
    code only checked the magnitude.

    Returns None when the side is unusable, so the caller drops the row rather
    than guessing.
    """
    if not selection:
        return None
    if selection == chosen_selection:
        return chosen_line
    if {selection, chosen_selection} == _MIRRORED_SIDES:
        return -chosen_line
    return chosen_line


def _fair_value_fields(
    market_sides: Iterable[Mapping[str, Any]],
    *,
    selection: Any,
    price: int,
    best_price: int,
) -> dict[str, Any]:
    """No-vig fair probability for `selection`, plus what it implies (#238)."""
    from syndicate.features.shared.opportunity_signals import (
        american_price,
        consensus_fair_probability,
        expected_value_pct,
        hold_pct,
    )

    freshest: dict[tuple[str, str], tuple[str, int]] = {}
    for row in market_sides or ():
        book = str(row.get("bookmaker") or "")
        sel = str(row.get("selection") or "")
        if not book or not sel:
            continue
        observed = str(row.get("book_updated_at") or row.get("snapshot_ts") or row.get("captured_at") or "")
        previous = freshest.get((book, sel))
        if previous is None or observed >= previous[0]:
            try:
                freshest[(book, sel)] = (observed, int(row["price"]))
            except (TypeError, ValueError, KeyError):
                continue

    by_book: dict[str, dict[str, int]] = {}
    for (book, sel), (_observed, book_price) in freshest.items():
        by_book.setdefault(book, {})[sel] = book_price

    # SIMULTANEITY. The shard is an append-only log over the whole day including
    # live play, so a book's "latest" over can be hours away from its latest
    # under. De-vigging those together is not de-vigging a market, it is mixing
    # two game states -- and it does not fail quietly: on production rows this
    # produced Myles Straw at -33% hold / +135% EV and Max Clark at -18% / +47%,
    # numbers that would have gone straight to the top of the board.
    for book in list(by_book):
        stamps = [
            _epoch_seconds(freshest[(book, sel)][0])
            for sel in by_book[book]
            if (book, sel) in freshest
        ]
        usable = [stamp for stamp in stamps if stamp is not None]
        if len(usable) != len(by_book[book]) or (usable and max(usable) - min(usable) > _FAIR_PAIR_TOLERANCE_S):
            del by_book[book]

    wanted = str(selection or "")
    consensus = consensus_fair_probability(by_book)
    if not consensus or wanted not in consensus:
        return {"fair_probability": None, "fair_price": None, "hold_pct": None, "sides_quoted": 0}

    fair = consensus[wanted]
    # Hold is quoted from the BEST price on each side -- the market a bettor who
    # shops can actually get, not any single book's margin.
    best_by_selection: dict[str, int] = {}
    for (_book, sel), (_observed, book_price) in freshest.items():
        current = best_by_selection.get(sel)
        if current is None or _implied_probability(book_price) < _implied_probability(current):
            best_by_selection[sel] = book_price

    hold = hold_pct(list(best_by_selection.values()))
    # A genuine arbitrage is SMALL -- the one real arb measured in production was
    # -0.97%. A double-digit negative hold is not a gift, it is a dead leg on one
    # side, and publishing the fair price derived from it would put the most
    # wrong rows at the very top of the board (EV ranks descending).
    if hold is not None and hold < _IMPLAUSIBLE_HOLD_PCT:
        return {"fair_probability": None, "fair_price": None, "hold_pct": None, "sides_quoted": 0}

    return {
        "fair_probability": round(fair, 6),
        "fair_price": american_price(fair),
        "hold_pct": hold,
        "sides_quoted": len(consensus),
        "ev_pct": expected_value_pct(price, fair),
        "best_ev_pct": expected_value_pct(best_price, fair),
    }


def quote_ref(
    quotes_for_market: Iterable[Mapping[str, Any]],
    *,
    chosen_bookmaker: str | None = None,
    now: datetime | None = None,
    market_sides: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """The board/ledger-facing description of a price: which book, what number,
    when that book moved it, and how it compares to everyone else quoting it.

    This is the object the read path never had. A Layer 2 candidate row is built
    from display_pick/ev_pct/p_win/market_label/selection and carries no price,
    no book and no timestamp -- which is why "which book has the edge" had
    nowhere to live and CLV had no opening price to record.

    `consensus_price` is here on purpose and matters as much as `price`. A best
    price 40 points clear of every other book is usually a stale or erroneous
    line rather than an edge; `price_rank: 1` alone is not evidence, and
    `price_rank: 1` against a tight consensus of six books is. Surfacing rank
    without consensus would invite exactly the wrong read.

    Pass `chosen_bookmaker` to describe a price we actually took (a logged bet);
    omit it to describe the best available.
    """
    rows = [row for row in (quotes_for_market or ()) if isinstance(row, Mapping) and row.get("price") is not None]
    if not rows:
        return None
    now = now or datetime.now(timezone.utc)

    ranked = sorted(rows, key=lambda row: int(row["price"]), reverse=True)
    chosen = None
    if chosen_bookmaker:
        wanted = str(chosen_bookmaker).strip().lower()
        chosen = next((row for row in ranked if str(row.get("bookmaker") or "").lower() == wanted), None)
    if chosen is None:
        chosen = ranked[0]

    price = int(chosen["price"])
    # Mean implied probability across books, converted back to a price-like
    # number. Averaging American odds directly is meaningless (the scale is
    # discontinuous at +/-100); averaging implied probability is not.
    #
    # Owned by `opportunity_signals` since 2026-08-15. This was hand-rolled here
    # AND in `book_grid`, and both copies disagreed with the owning converter at
    # the boundary (-100 vs +100 at exactly even money; ZeroDivisionError where
    # `american_price` refuses). Note this is the VIGGED average -- the no-vig
    # fair for the same market is `fair_fields` immediately below, and the two
    # must never be read as the same number.
    consensus_price = consensus_vigged_price(row["price"] for row in ranked)

    # #238: no-vig fair value, when the opposing side(s) were supplied. Absent
    # rather than guessed when they were not -- a one-sided "fair" price is just
    # the vigged price with a reassuring name on it.
    fair_fields = (
        _fair_value_fields(
            market_sides,
            selection=chosen.get("selection"),
            price=price,
            best_price=int(ranked[0]["price"]),
        )
        if market_sides is not None
        else {}
    )

    return {
        "bookmaker": chosen.get("bookmaker"),
        "price": price,
        "line": chosen.get("line"),
        **fair_fields,
        "book_updated_at": chosen.get("book_updated_at"),
        "captured_at": chosen.get("captured_at"),
        "book_age_seconds": _age_seconds(chosen.get("book_updated_at"), now=now),
        "capture_age_seconds": _age_seconds(chosen.get("captured_at"), now=now),
        "price_rank": ranked.index(chosen) + 1,
        "books_quoting": len(ranked),
        "best_price": int(ranked[0]["price"]),
        "best_bookmaker": ranked[0].get("bookmaker"),
        "consensus_price": consensus_price,
        # Absent, not zero, when the consensus refused -- a 0.0 would read as
        # "the best price IS the consensus", the opposite of "no consensus".
        "edge_vs_consensus_pct": (
            round((_implied_probability(consensus_price) - _implied_probability(price)) * 100, 2)
            if consensus_price is not None
            else None
        ),
        "alternatives": [
            {"bookmaker": row.get("bookmaker"), "price": int(row["price"]), "line": row.get("line")}
            for row in ranked
        ],
    }


def _normalize_token(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().replace("_", " ").replace("-", " ").split())


# `#414`. The identity scan was the whole board-build cost, measured rather than
# guessed: eight production samples fit `total_s = 19.86s per million rows
# walked`, intercept -1.07s, R^2 = 0.918. Every call walked the full shard
# (82,956-85,948 rows), because identity was decided by a linear pass.
#
# WHY AN INDEX IS SAFE HERE, INCLUDING FOR TEAMS. `event_id` and `player_name`
# are exact-token compares, so they are ordinary dict keys. Teams are NOT --
# `_row_teams_match` delegates to the per-sport alias maps, and "chc" vs
# "chicago cubs" is exactly the gap that made a pure string heuristic fail
# (0 of 108 candidates priced, 2026-08-06). But that predicate reads ONLY
# `row["home_team"]` and `row["away_team"]`, so two rows carrying the same pair
# can never disagree. A shard holds ~15 distinct pairs against ~83k rows, so the
# fuzzy matcher runs once per PAIR instead of once per ROW, with identical
# results. Nothing about identity is loosened.
#
# Lifetime is tied to the rows cache by construction: same key, and any key not
# present in `_BOOK_QUOTES_CACHE` is dropped. The index can never outlive or
# disagree with the rows it describes, so a compaction or mtime change
# invalidates both together. It stores row POSITIONS, not rows.
_BOOK_QUOTES_INDEX_CACHE: "OrderedDict[tuple[str, int, int], dict[str, Any]]" = OrderedDict()


def _build_quote_shard_index(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_event: dict[str, list[int]] = {}
    by_player: dict[str, list[int]] = {}
    team_groups: dict[tuple[str, str], list[int]] = {}
    for position, row in enumerate(rows):
        event_token = _normalize_token(row.get("event_id"))
        if event_token:
            by_event.setdefault(event_token, []).append(position)
        player_token = _normalize_token(row.get("player_name"))
        if player_token:
            by_player.setdefault(player_token, []).append(position)
        pair = (str(row.get("home_team") or ""), str(row.get("away_team") or ""))
        if pair != ("", ""):
            team_groups.setdefault(pair, []).append(position)
    return {"by_event": by_event, "by_player": by_player, "team_groups": team_groups}


def _quote_shard_index(rows: list[dict[str, Any]], cache_key: tuple[str, int, int] | None) -> dict[str, Any]:
    if cache_key is None:
        # Unkeyable path (missing file stat). Build once, do not cache -- an
        # unkeyed entry could never be invalidated.
        return _build_quote_shard_index(rows)
    cached = _BOOK_QUOTES_INDEX_CACHE.get(cache_key)
    if cached is not None:
        _BOOK_QUOTES_INDEX_CACHE.move_to_end(cache_key)
        return cached
    index = _build_quote_shard_index(rows)
    _BOOK_QUOTES_INDEX_CACHE[cache_key] = index
    # `#435`. Follows the cache this index's POSITIONS point into, which is now
    # the reduced one. This read `_BOOK_QUOTES_CACHE`, and leaving it that way
    # after the caller switched readers would have marked every entry stale the
    # instant it was inserted -- rebuilding the index on every call and quietly
    # undoing `#414`.
    for stale in [key for key in _BOOK_QUOTES_INDEX_CACHE if key not in _BOOK_QUOTES_LATEST_CACHE]:
        _BOOK_QUOTES_INDEX_CACHE.pop(stale, None)
    return index


def quote_ref_for_bet(
    *,
    sport: Any,
    date_str: Any,
    event_id: Any = None,
    market: Any = None,
    selection: Any = None,
    line: Any = None,
    player_name: Any = None,
    bookmaker: Any = None,
    home_team: Any = None,
    away_team: Any = None,
    matchup: Any = None,
    now: datetime | None = None,
) -> dict[str, Any] | None:
    """Resolve the quote a bet was struck against.

    IDENTITY IS A HARD FILTER. An earlier version narrowed progressively with a
    `narrowed or candidates` fallback at every step, so a bet whose event did
    not match simply fell through to the whole day's rows and came back with
    some *other* game's price. That is strictly worse than returning nothing:
    a missing quote is visibly missing, a wrong one silently misprices the card
    and, once #213 records it at bet time, poisons CLV. Verified against
    production 2026-08-06, where MLB candidates carry a StatsAPI gamePk
    (`824804`) while quotes carry an OddsAPI event hash, so EVERY MLB row hit
    that fallback.

    So at least one identity signal must actually match:
      - `event_id`, when both sides carry the same id space;
      - `player_name`, which is the reliable cross-sport join for props and
        the one field board rows and quote rows word identically;
      - both teams, tolerating tri-code vs full-name (board rows say
        "LAA @ BAL", quote rows say "Baltimore Orioles").
    If none matches, return None.

    Market/selection/line stay SOFT after that, because the board's wording is
    not OddsAPI's ("moneyline" vs "h2h", a team name vs "home") and narrowing
    to nothing on a vocabulary difference would throw away a correct match.
    """
    # `#435`. LATEST-PER-KEY, not every observation. This function answers "what
    # is the current price for this bet", so superseded snapshots of the same
    # quote key could never be the answer -- and holding them is what made one
    # end-of-day MLB shard cost ~1,162MB resident.
    #
    # `_quote_shard_index` below caches POSITIONS into this exact list, so the
    # two must not diverge: it is keyed on the shard's (path, mtime, size), it
    # has one call site, and that site is here.
    rows = read_book_quotes_latest(str(sport or ""), str(date_str or ""))
    if not rows:
        return None

    wanted_event = _normalize_token(event_id)
    wanted_player = _normalize_token(player_name)
    wanted_teams = _team_tokens(home_team, away_team, matchup)

    # `#414`. Narrow to rows that COULD match before testing anything. A row can
    # only be identified by an exact `event_id`, an exact `player_name`, or a
    # team pair the alias matcher accepts -- so any row outside this union would
    # have failed all three predicates anyway, and skipping it changes nothing.
    index = _quote_shard_index(rows, _book_quotes_cache_key(resolve_book_quotes_path(str(sport or ""), str(date_str or ""))))
    positions: set[int] = set()
    if wanted_event:
        positions.update(index["by_event"].get(wanted_event, ()))
    if wanted_player:
        positions.update(index["by_player"].get(wanted_player, ()))
    if wanted_teams:
        # Once per distinct pair (~15 a slate), not once per row (~83k). Same
        # predicate, same inputs -- `_row_teams_match` reads only these two
        # fields, so every row in a group gets the answer its pair earned.
        for (home_value, away_value), group in index["team_groups"].items():
            if _row_teams_match({"home_team": home_value, "away_team": away_value}, wanted_teams, sport):
                positions.update(group)

    identified: list[Mapping[str, Any]] = []
    hit_event = hit_player = hit_teams = 0
    # Sorted, so `identified` keeps shard order exactly as the full scan left it.
    # Downstream narrowing and best-price selection are order-sensitive at the
    # tie, and this is a join whose wrong answers are silent.
    for position in sorted(positions):
        row = rows[position]
        if wanted_event and _normalize_token(row.get("event_id")) == wanted_event:
            identified.append(row)
            hit_event += 1
            continue
        if wanted_player and _normalize_token(row.get("player_name")) == wanted_player:
            identified.append(row)
            hit_player += 1
            continue
        if wanted_teams and _row_teams_match(row, wanted_teams, sport):
            identified.append(row)
            hit_teams += 1
    # Per call, not per row -- see _QUOTE_JOIN_STATS. `rows_walked` still means
    # rows actually walked, so the metric stays honest across this change: it
    # was len(rows) when identity needed a full scan and is now the candidate
    # union. `shard_rows` carries what the full scan would have cost, so the
    # ratio between them is readable on the same line rather than needing a
    # before/after deploy to see.
    _bump("calls")
    _bump("rows_walked", len(positions))
    _bump("shard_rows", len(rows))
    if hit_event:
        _bump("by_event")
    elif hit_player:
        _bump("by_player")
    elif hit_teams:
        # The expensive path: the cheap key missed and every row was alias-resolved.
        _bump("by_teams_fallthrough")
    else:
        _bump("no_identity")
    if not identified:
        return None

    candidates = list(identified)
    wanted_market = _normalize_token(market)
    if wanted_market:
        narrowed = [
            row for row in candidates
            if _normalize_token(row.get("market")) == wanted_market
            or _MARKET_ALIASES.get(wanted_market) == _normalize_token(row.get("market"))
        ]
        candidates = narrowed or candidates
    wanted_selection = _normalize_token(selection)
    if wanted_selection:
        narrowed = [row for row in candidates if _selection_matches(row, wanted_selection)]
        candidates = narrowed or candidates
    line_value = _coerce_line(line)
    if line_value is not None:
        narrowed = [row for row in candidates if _coerce_line(row.get("line")) == line_value]
        candidates = narrowed or candidates

    grouped = quotes_by_market(candidates)
    if not grouped:
        return None
    # Narrowing can still leave more than one market (no line given, several
    # alternates). Prefer the one the most books quote -- the main line.
    best_key = max(grouped, key=lambda key: len(grouped[key]))
    chosen_market = grouped[best_key]
    # #238: hand the opposing side(s) in so the quote can carry a no-vig fair
    # price. Sourced from `identified` rather than `candidates`, because the
    # market/selection/line narrowing above has by then filtered the other side
    # out by construction -- it narrows TO one selection, which is exactly what
    # de-vigging needs the complement of.
    return quote_ref(
        chosen_market,
        chosen_bookmaker=bookmaker,
        now=now,
        market_sides=market_sides_for_quote(identified, chosen_market[0]),
    )


def _team_tokens(home_team: Any, away_team: Any, matchup: Any) -> set[str]:
    """Whatever team identifiers a caller could supply, as comparable tokens.

    Board rows carry `matchup` as "AWAY @ HOME" tri-codes and often no
    home_team/away_team at all, so the matchup string has to be split.
    """
    tokens = {_normalize_token(home_team), _normalize_token(away_team)}
    text = str(matchup or "").strip()
    if text:
        for part in text.replace(" vs ", " @ ").split("@"):
            token = _normalize_token(part)
            if token:
                tokens.add(token)
    return {token for token in tokens if token}


def _row_teams_match(row: Mapping[str, Any], wanted: set[str], sport: Any) -> bool:
    """True when BOTH of a quote row's teams are named by the caller.

    Both, not either: one shared team is not a game -- two clubs play twice in a
    series, and an either-match would join a Tuesday bet to a Wednesday price.

    Resolution is delegated to team_aliases, which uses the real per-sport maps.
    A pure string heuristic cannot do this: "chc" is neither a prefix of
    "chicago" nor the initials of "chicago cubs", and that single gap is why
    0 of 108 board candidates carried a quote in production on 2026-08-06.
    """
    from syndicate.features.shared.team_aliases import teams_match

    matched = 0
    for key in ("home_team", "away_team"):
        row_team = row.get(key)
        if not str(row_team or "").strip():
            continue
        if any(teams_match(sport, token, row_team) for token in wanted):
            matched += 1
    return matched >= 2


def _selection_matches(row: Mapping[str, Any], wanted: str) -> bool:
    row_selection = _normalize_token(row.get("selection"))
    if not row_selection:
        return False
    if row_selection == wanted:
        return True
    # Board picks read "Under 0" / "Over 1.5"; quote rows say "under"/"over".
    if wanted.startswith(row_selection) or row_selection.startswith(wanted.split()[0]):
        return True
    if _normalize_token(row.get("home_team")) == wanted and row_selection == "home":
        return True
    if _normalize_token(row.get("away_team")) == wanted and row_selection == "away":
        return True
    return False


# Board wording -> OddsAPI market key. Only the collisions that actually occur;
# an unknown market simply fails to narrow rather than mismatching.
_MARKET_ALIASES: dict[str, str] = {
    "moneyline": "h2h",
    "ml": "h2h",
    "money line": "h2h",
    "spread": "spreads",
    "ats": "spreads",
    "run line": "spreads",
    "puck line": "spreads",
    "total": "totals",
    "over under": "totals",
    "ou": "totals",
}


def quotes_by_market(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Group quote rows by cross-book market identity, keeping only the freshest
    observation per book so `quote_ref` compares one price per book rather than
    every price each book has posted today."""
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows or ():
        if not isinstance(row, Mapping) or row.get("price") is None:
            continue
        key = (market_key_for_quote(row), str(row.get("bookmaker") or ""))
        observed = str(row.get("book_updated_at") or row.get("snapshot_ts") or row.get("captured_at") or "")
        previous = latest.get(key)
        if previous is None or observed >= str(
            previous.get("book_updated_at") or previous.get("snapshot_ts") or previous.get("captured_at") or ""
        ):
            latest[key] = dict(row)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for (market, _book), row in latest.items():
        grouped.setdefault(market, []).append(row)
    return grouped


# ---------------------------------------------------------------------------
# Compaction: gzip CLOSED shards in place.
#
# WHY COMPRESS RATHER THAN DELETE OR DOWNSAMPLE. `book_quotes` is the largest
# family on every disk (1.3GB on web, 196.4 MB/day of new data measured
# 2026-08-12) and it is also the one family that genuinely cannot be
# regenerated -- a price at a moment is gone once it is gone, and settlement and
# CLV both read the history. That tension is what made retention hard.
#
# It dissolves on measurement. These shards are dense in INFORMATION and highly
# redundant in TEXT: 99.5% of rows carry a genuine price change (the writer
# already dedupes unchanged prices -- see `_KEY_FIELDS`), but every line repeats
# the same 17 keys, the same team names and near-identical timestamps. Measured
# on mlb/2026-08-09:
#
#     raw 207.4 MB  ->  gzip -6  5.4 MB   (38.7x, 4.9s single pass)
#
#     book_quotes steady state at 196.4 MB/day
#        30d     raw   5.8 GB      gzipped   0.1 GB
#       120d     raw  23.0 GB      gzipped   0.6 GB
#       365d     raw  70.0 GB      gzipped   1.8 GB
#
# So a FULL YEAR of captures costs less disk than three days does today, with
# every tick preserved exactly. Downsampling (keep open/close + N ticks) would
# also have worked and was the obvious move before this was measured -- it is
# strictly worse, because it throws away real price movement to buy space that
# compression gives for free.
#
# NOT APPLIED TO TODAY'S SHARD. It is append-only and still being written;
# appending to a gzip member yields a file that decompresses to the first member
# only. `book_quotes_path` therefore stays plain-text and this only ever touches
# dates strictly before today.
# ---------------------------------------------------------------------------

_COMPRESS_CHUNK_BYTES = 8 * 1024 * 1024


def _shard_date(path: Path) -> str:
    return path.name.split(".", 1)[0]


def compress_closed_shards(
    *,
    sport: str,
    today: str,
    apply: bool = False,
    min_age_days: int = 1,
) -> dict[str, Any]:
    """Gzip every `book_quotes` shard older than `min_age_days`.

    DRY RUN BY DEFAULT. `apply=False` reports what it would do and touches
    nothing.

    The original is removed only after the compressed copy has been read back
    and confirmed to hold the same number of lines. That verification is not
    ceremony: Render is the source of truth and the git tree is a lossy mirror,
    so for these files the copy on this disk may be the only one in existence.
    A compaction that half-worked and then deleted its input would be
    indistinguishable from a capture outage weeks later, when someone tries to
    settle against it.
    """
    from datetime import date as _date

    root = book_quotes_path(sport, today).parent
    result: dict[str, Any] = {
        "sport": sport,
        "apply": bool(apply),
        "compressed": [],
        "skipped": {},
        "bytes_before": 0,
        "bytes_after": 0,
    }
    if not root.is_dir():
        result["skipped"]["no_directory"] = 1
        return result

    def _skip(reason: str) -> None:
        result["skipped"][reason] = int(result["skipped"].get(reason, 0)) + 1

    try:
        today_date = _date.fromisoformat(str(today).strip())
    except ValueError:
        result["skipped"]["bad_today"] = 1
        return result

    for path in sorted(root.glob("*.jsonl")):
        try:
            shard_date = _date.fromisoformat(_shard_date(path))
        except ValueError:
            # Undated or oddly-named: never guess. An unrecognised name is not
            # evidence the file is disposable.
            _skip("undated")
            continue
        if (today_date - shard_date).days < max(1, int(min_age_days)):
            _skip("too_recent")
            continue
        packed = path.with_name(path.name + ".gz")
        if packed.exists():
            _skip("already_compressed")
            continue

        raw_bytes = path.stat().st_size
        result["bytes_before"] += raw_bytes
        if not apply:
            result["compressed"].append({"path": str(path), "bytes_before": raw_bytes, "dry_run": True})
            continue

        tmp = packed.with_name(packed.name + ".tmp")
        try:
            source_lines = 0
            with path.open("rb") as src, gzip.open(tmp, "wb", compresslevel=6) as dst:
                while True:
                    chunk = src.read(_COMPRESS_CHUNK_BYTES)
                    if not chunk:
                        break
                    source_lines += chunk.count(b"\n")
                    dst.write(chunk)
            # Read the compressed copy back before trusting it.
            packed_lines = 0
            with gzip.open(tmp, "rb") as check:
                while True:
                    chunk = check.read(_COMPRESS_CHUNK_BYTES)
                    if not chunk:
                        break
                    packed_lines += chunk.count(b"\n")
            if packed_lines != source_lines:
                tmp.unlink(missing_ok=True)
                _skip("verify_line_count_mismatch")
                print(
                    f"[odds_book_quotes] COMPACT_VERIFY_FAILED path={path} "
                    f"source_lines={source_lines} packed_lines={packed_lines} -- ORIGINAL KEPT",
                    flush=True,
                )
                continue
            os.replace(tmp, packed)
            path.unlink()
        except Exception as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            _skip(f"error:{type(exc).__name__}")
            print(f"[odds_book_quotes] COMPACT_FAILED path={path} error={type(exc).__name__}: {exc}", flush=True)
            continue

        after = packed.stat().st_size
        result["bytes_after"] += after
        result["compressed"].append(
            {"path": str(packed), "bytes_before": raw_bytes, "bytes_after": after, "lines": source_lines}
        )

    if not apply:
        result["bytes_after"] = 0
    saved = result["bytes_before"] - result["bytes_after"]
    result["bytes_saved"] = saved if apply else None
    print(
        "[odds_book_quotes] COMPACT "
        + json.dumps(
            {
                "sport": sport,
                "apply": bool(apply),
                "files": len(result["compressed"]),
                "mb_before": round(result["bytes_before"] / (1024 * 1024), 1),
                "mb_after": round(result["bytes_after"] / (1024 * 1024), 1),
                "skipped": result["skipped"],
            },
            sort_keys=True,
        ),
        flush=True,
    )
    return result
