"""Match a Kalshi market to a board row -- the join Stage D actually needs.

WHY THIS IS THE HARD PART. Kalshi and the board describe the same bet in two
unrelated vocabularies:

    Kalshi  ticker KXMLBKS-..., title "Andrew Abbott: 7+ strikeouts?",
            YES/NO, price in dollars
    board   market `pitcher_strikeouts`, player_name "Andrew Abbott",
            line 6.5, side Over/Under, price in American odds

Nothing lines up automatically, and `#505` is what a wrong join costs: the
settlement path matched on an id that changed whenever the price moved and
reported **4,560 `no_key_match` of 8,276**. So every mapping here is explicit,
every failure is named, and nothing is inferred from a pattern that merely
looks right.

--------------------------------------------------------------------------
"7+" IS OVER 6.5, AND OFF-BY-A-HALF WOULD MISMATCH EVERY SINGLE LINE
--------------------------------------------------------------------------

Kalshi states a threshold as "at least N". YES on "7+ strikeouts" pays when the
pitcher records 7 or more. The board states the same bet as a half-point line:
Over 6.5 pays at 7 or more. So

    Kalshi YES at threshold N  ==  board Over  (N - 0.5)
    Kalshi NO  at threshold N  ==  board Under (N - 0.5)

Matching "7+" against a line of 7.0 would find nothing, and -- worse -- matching
it against Over 7.5 would find a DIFFERENT BET and price it confidently. This is
the same shape as the cents/dollars error the probe caught: a convention
mismatch that produces plausible numbers rather than an obvious failure.

--------------------------------------------------------------------------
SIDES ARE NOT SYMMETRIC AND ARE NOT DERIVED FROM EACH OTHER
--------------------------------------------------------------------------

`yes_ask_dollars` and `no_ask_dollars` are separately quoted; they do not sum to
1 (the gap is the spread). Each board side is matched to its OWN Kalshi side and
priced from that side's ask -- deriving the Under from the Over's price would
erase the spread and invent an edge that is not there.
"""

from __future__ import annotations

import datetime as _dt
import os
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

__all__ = [
    "normalize_person",
    "join_kalshi_to_board",
    "kalshi_ladder_monotonic_mode",
    "kalshi_price_resolver",
    "kalshi_ticker_resolver",
]

# "Andrew Abbott: 7+ strikeouts?" / "Andrew Abbott: 17+ Outs Recorded?"
_PROP_TITLE = re.compile(
    r"^\s*(?P<player>[^:]+?)\s*:\s*(?P<threshold>\d+)\s*\+\s*(?P<stat>.+?)\s*\??\s*$"
)

# THE CATALOGUE'S NAMES, re-exported rather than restated. Two modules with
# their own spelling of the same refusal is how a log line and a test end up
# disagreeing about what happened.
from syndicate.features.shared.kalshi_catalogue import (  # noqa: E402
    REASON_COMBINATORIAL,
    game_date_from_ticker,
    REASON_OUT_OF_SCOPE,
    REASON_UNMAPPED_SERIES,
    REASON_UNMAPPED_STAT,
    REASON_UNREADABLE_TITLE,
)

# Renamed from `market_closes_on_another_date`, which named the field the
# check USED rather than the fact it asserts -- and that field turned out to be
# the wrong one. A reason string that describes a mechanism goes stale the
# moment the mechanism is corrected; this one describes the finding.
# The horizon a soccer fixture may sit ahead of the slate being committed.
# NOT A NEW NUMBER: `polymarket_board_join._FORWARD_HORIZON_DAYS` is 14 and
# fixed this identical defect for this identical sport. Two joins that must
# agree about which fixtures are reachable should not disagree by a constant.
_SOCCER_FORWARD_HORIZON_DAYS = 14

# -------------------------------------------------------------------------
# THE SAME DEFECT, ON A SECOND SPORT -- AND THE COST IS MEASURED
# -------------------------------------------------------------------------
#
# "soccer's board rows carry the slate date while its markets carry the
# fixture date" (see `_date_ok`) is not a fact about soccer. It is a fact
# about any sport whose board is a FORWARD SLATE, and NCAAF is one.
#
# MEASURED 2026-09-09 on production, `/api/portfolio/paper?date=2026-09-09`:
# the Kalshi plan sized **11 positions, every one NCAAF, every one
# `price_source='aggregator'` with NO `venue_ticker`** -- matching the same
# tick's `PAPER2_PLAN_WRITTEN ... venue=kalshi ... placeable_committed=0/11`.
# Their `commence_time`s are 2026-09-11/12, so every corresponding Kalshi
# market died in `_date_ok` below as `market_is_for_another_date` purely
# because `sport != "soccer"`.
#
# AND KALSHI LISTS THEM. `[kalshi_odds] BY_GAME_DATE`, same day, for
# 2026-09-12: `KXNCAAFGAME 182, KXNCAAFSPREAD 400, KXNCAAFTOTAL 400` -- the
# exact three families those rows want (h2h / spreads / totals, `segment=full`).
# None of those three appear in `unreadable_by_series`, so their titles
# already classify; the date gate is the only thing in the way.
#
# NOT AUTOMATICALLY SAFE FOR EVERY DATE, WHICH IS WHY THIS IS PER-SPORT AND
# HORIZONED. 2026-09-11 carries ONLY segment families for NCAAF
# (`KXNCAAF1HSPREAD/1HTOTAL/1Q..4Q`), so the two 09-11 rows in that plan must
# still refuse -- and they do, on `_segments_agree`, which is a real predicate
# rather than this date accident. That is the point: widening the date does
# not weaken any identity check, it just stops one check from standing in for
# all of them.
#
# ABSENT MEANS `soccer` -- EXACTLY TODAY'S BEHAVIOUR. A deploy without an env
# decision is a byte-identical no-op, and the counter below is what makes the
# decision readable before any money moves.
_FORWARD_HORIZON_DAYS: dict[str, int] = {
    # Unchanged, and deliberately the same constant as
    # `polymarket_board_join._FORWARD_HORIZON_DAYS`.
    "soccer": _SOCCER_FORWARD_HORIZON_DAYS,
    # A college football week. The board's forward NCAAF rows sit 2-3 days
    # out; 7 covers a full week without reaching into the NEXT one, where a
    # club pair can legitimately recur and `event_matches_two_games` would be
    # the only thing standing between us and a bet on the wrong game.
    "ncaaf": 7,
    "nfl": 7,
}
_DEFAULT_FORWARD_SPORTS = ("soccer",)


def _forward_date_sports() -> frozenset[str]:
    """Which sports may pair a Kalshi market dated AHEAD of the slate.

    `SYNDICATE_KALSHI_FORWARD_DATE_SPORTS`, a comma list. Absent -> `soccer`,
    which is what this file did before the list existed. `off`/`none` disables
    the widening for every sport, which is the old
    `SYNDICATE_KALSHI_SOCCER_FORWARD_DATES=off` kill switch generalised --
    that variable is still honoured, and still only speaks for soccer.
    """
    raw = str(os.environ.get("SYNDICATE_KALSHI_FORWARD_DATE_SPORTS") or "").strip()
    if not raw:
        sports = set(_DEFAULT_FORWARD_SPORTS)
    elif raw.lower() in {"0", "off", "false", "no", "none"}:
        sports = set()
    else:
        sports = {p.strip().lower() for p in raw.split(",") if p.strip()}
    if not _soccer_forward_dates_enabled():
        # The original kill switch, kept literal: it turns SOCCER off and says
        # nothing about any other sport. Folding it into a blanket disable
        # would silently re-scope a variable somebody set for one reason.
        sports.discard("soccer")
    return frozenset(sports)


def _soccer_forward_dates_enabled() -> bool:
    """Kill switch for the soccer forward-date widening. ON by default.

    Present so the widening can be turned off without a code deploy if a
    production reading ever shows a soccer market pairing to the wrong
    fixture -- the one failure this change could cause. `off` restores the
    exact-date behaviour for every sport.
    """
    return str(
        os.environ.get("SYNDICATE_KALSHI_SOCCER_FORWARD_DATES") or ""
    ).strip().lower() not in {"0", "off", "false", "no"}


REASON_WRONG_DATE = "market_is_for_another_date"
# Split out from the above: this one means the player, market and line all
# matched a board row and ONLY the date disagreed. Same refusal, opposite
# diagnosis -- one says Kalshi is quoting a slate we are not looking at, the
# other says our date field is wrong.
REASON_WOULD_MATCH_WRONG_DATE = "would_match_but_wrong_date"
REASON_NO_BOARD_ROW = "no_matching_board_row"
REASON_NO_PRICE = "no_kalshi_price"
# A market whose title does not say which game it is. Distinct from every other
# refusal: these are markets we CAN read and CANNOT yet place, so the number is
# the size of the game-lines gap rather than a defect.
REASON_NEEDS_EVENT_MAPPING = "needs_event_mapping"
# The game-line resolution outcomes, each counted by name. `unmatched` is the
# one that says which club-code ALIASES to add; `ambiguous` means two of our
# own games produce the same code pair (a doubleheader) and must never be
# guessed between. `disabled` means it WOULD have resolved and the flag is off,
# which is what makes the measurement readable before anything is priced.
REASON_EVENT_UNMATCHED = "event_not_on_our_board"
REASON_EVENT_AMBIGUOUS = "event_matches_two_games"
# THE NO LEG OF A THREE-WAY IS NOT A BOARD ROW. On a soccer h2h, NO on "Villarreal
# wins" pays on a draw AND on an Espanyol win, so it is not the Espanyol row's
# bet, and NO on "Tie is the result" is not either club's. The two-way NO is the
# other club (MLB, NFL, NHL); the three-way NO is a double chance, which the
# board does not carry. Counted per board row it was refused for.
REASON_THREE_WAY_NO_LEG = "three_way_no_leg_is_not_a_board_bet"
# The OTHER club's h2h row, met by a "<Club> wins" market. Not a gap: that club
# has its own `-<CODE>` contract and is matched from it. See the join's h2h branch.
REASON_ML_OTHER_CLUB = "moneyline_other_club_has_its_own_contract"
# The winner families the moneyline rules below apply to. `h2h_3_way` reaches the join only from the NBA segment-winner
# series (`kalshi_catalogue.NBA_SEGMENT_WINNERS_ENV`, absent = off): one contract per club plus TIE, as soccer's h2h.
_MONEYLINE_KEYS = frozenset({"h2h", "h2h_3_way"})
# A PROP contract whose game could not be pinned to one of the board rows it
# keys onto. A prop's key is (market, player, line) -- no game -- so on a
# doubleheader the same player's rows from BOTH halves share it, and the
# ticker's own `...G1`/`...G2` event is the only thing that says which one the
# contract settles on. Refused rather than guessed: a contract paired with the
# other half's row is an order on the wrong game.
REASON_PROP_GAME_UNRESOLVED = "prop_game_not_resolved"
REASON_GAME_LINES_DISABLED = "game_lines_disabled"
# INSIDE THE HORIZON, AND THIS SPORT IS NOT ON THE FORWARD LIST.
#
# Split out of `market_is_for_another_date` on purpose, and it is the whole
# reachability instrument for `SYNDICATE_KALSHI_FORWARD_DATE_SPORTS`. The old
# counter cannot answer the only question that matters before flipping a flag
# --  "how many markets WOULD this admit?" -- because it sums a stale game
# from last week, a futures contract, and a fixture two days out into one
# number. This one counts exactly the population the flag governs, so the
# decision is a READING taken with the flag still off, not a prediction.
#
# Same shape as `REASON_GAME_LINES_DISABLED` directly above, for the same
# reason: "resolved, and still not priced" is a different fact from "we could
# not resolve it", and one impersonating the other is `#505`.
REASON_FORWARD_DATE_SPORT_OFF = "forward_date_sport_not_enabled"
# A team-named game line whose club we cannot place on either side of the
# resolved game. Its own reason because it is the LAST guard before a bet
# on the wrong team, and it must never be quietly folded into "no row".
REASON_TEAM_SIDE_UNRESOLVED = "team_side_unresolved"
# A board row sitting at one of the two lines a spread market can name, but
# wearing the OTHER club. Counted by name rather than skipped: this is how many
# Kalshi spreads describe a margin our board never wrote a row for, and a silent
# `continue` here is exactly the shape `learnings.md` forbids.
REASON_SPREAD_ORIENTATION = "spread_line_orientation_mismatch"
# A market whose ticker carries no readable game date. Separated from every
# other refusal because it is the ONLY one that would previously have been
# silently mis-dated instead of refused.
REASON_UNDATABLE = "no_game_date_in_ticker"

# The board row is for part of a game and this venue market is for a different
# part -- or for a part we cannot name. NOT a match, and NOT silent.
#
# `#600`-adjacent in shape but a different defect: `_match_key`/`_row_key` were
# five-tuples with no `segment`, so a board row for "under 2.5, first 3 innings"
# matched Kalshi's FULL-GAME `KXMLBTOTAL` on game + market + line + side, and
# nothing checked that the contract covers a different portion of the game.
# Measured 2026-08-28: five orders, $7.08, all segment bets on full-game
# tickets. See `kalshi_catalogue._SERIES_SEGMENT` for the list.
REASON_SEGMENT_MISMATCH = "segment_has_no_matching_series"

# The series is ANOTHER COMPETITION than the board's, though the catalogue gave
# it the board's sport. See `series_competition_verdict`. Reported per series in
# `competition_refused_by_series`.
REASON_SERIES_COMPETITION = "series_competition_not_on_board"

# --------------------------------------------------------------------------
# LADDER MONOTONICITY -- the arithmetic check, ported from Polymarket
# --------------------------------------------------------------------------
#
# `polymarket_board_join.py` has carried this since 2026-08-29 and Kalshi has
# not: grepping `monoton` across `syndicate/`, `pipeline/` and `scripts/` on
# 2026-09-09 matched Polymarket's join and its coverage audit, nothing else.
# Kalshi is the venue that actually places orders, so the gap sat on the
# expensive side.
#
# THE INVARIANT IS ARITHMETIC, NOT A MODEL OPINION. On one fixture, one market
# and one side, the probabilities across the rungs of a ladder have a forced
# ordering. If they contradict each other, the pairing that produced them is
# untrustworthy at EVERY rung, which is why a violation condemns the whole
# ladder rather than the rung that trips it -- picking a winner between two
# contradicting rungs is the same guess this file refuses everywhere else.
#
# It needs no fair value and no reference book, so it sees exactly what the
# price-comparison instruments cannot.
REASON_LADDER_NOT_MONOTONIC = "ladder_not_monotonic"

# Two rungs quoted a tick apart are noise, not a contradiction. THE SAME 0.02
# POLYMARKET USES (`polymarket_board_join.py`, `if worst > 0.02`) -- deliberately
# not re-derived, because two venues carrying two tolerances for one arithmetic
# invariant is a difference nobody would be able to explain later.
LADDER_TOLERANCE = 0.02

# WHICH WAY EACH SIDE'S LADDER MUST RUN, and getting this backwards would
# condemn every healthy ladder instead of the broken ones.
#
#   -1  probability must NOT RISE as the line rises
#   +1  probability must NOT FALL as the line rises
#
# TOTALS. `over` at a higher line is a strictly harder outcome -- over 3.5 runs
# cannot be likelier than over 2.5 in the same game -- so P(over) is
# non-increasing. `under` is its complement and runs the other way.
#
# SPREADS RUN THE OPPOSITE WAY FROM TOTALS, and this is the half of the rule
# that is easy to get wrong. The board writes a spread as a SIGNED line against
# one club: that club's row at line `L` pays when its margin beats `-L`
# (`TEX -1.5` needs a 2-run win; `TEX +1.5` survives a 1-run loss). So as `L`
# RISES the threshold FALLS and the bet gets EASIER: P(cover) is
# NON-DECREASING in the signed line. Both board sides carry their own signed
# line, so `home` and `away` take the same +1 -- the mirror is already in the
# sign of the number, not in the direction of the test.
#
# This is also why a spread ladder legitimately draws rungs from markets naming
# EITHER club: `_side_for_team` has already turned "Texas wins by over 1.5" into
# a `TEX -1.5` row and "…" into the `CWS +1.5` row. Both are rungs of the same
# away-side ladder and must be ordered together.
_LADDER_SIDE_DIRECTION: dict[str, int] = {
    "over": -1,
    "o": -1,
    "under": +1,
    "u": +1,
    "home": +1,
    "away": +1,
}

# MARKETS WHOSE LADDER IDENTITY THIS JOIN CANNOT STATE, so they are skipped by
# name rather than checked on a key that does not name the bet.
#
# A team total is one club's runs. The board row identity this join keys on
# (`_row_key`: event, market, player, line, side, segment) has NO slot for the
# club, and `_event_key` already collapses both clubs' `team_totals` rows at one
# line into a single list. Grouping a ladder on that key would put the home
# club's `over` rungs and the away club's `over` rungs into ONE ladder and
# manufacture a violation out of two individually clean books -- the precise
# failure Polymarket's join records for player props ("a join key for a player
# prop that omits the player is a defect that looks like a working join").
#
# Counted as `rungs_skipped_ambiguous_subject` rather than dropped silently.
_LADDER_AMBIGUOUS_MARKETS = frozenset({"team_totals", "team_total"})

# How many DISTINCT SERIES get a sample title. One per series, so the bound is
# on series rather than on samples.
#
# It was 10, and the noisiest families reached it before the quiet ones were
# named: on 2026-08-25 `by_series` reported eight soccer series as
# `unreadable_title` (413 markets) while not one soccer TITLE appeared in the
# sample. The grammar gap could be counted and not read, which cost a cycle.
# Named rather than written twice: the old literal lived here and in a test,
# and a bound nobody can find is a bound nobody revisits.
MAX_UNREADABLE_SAMPLES = 40


def game_lines_enabled() -> bool:
    """Are game lines allowed to be PRICED? Absent means no.

    Off by default and read per call rather than at import, so the flag can be
    turned on without a code deploy once the resolution numbers justify it.
    """
    import os

    raw = str(os.environ.get("SYNDICATE_KALSHI_GAME_LINES") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def kalshi_ladder_monotonic_mode() -> str:
    """`off` | `report` | `enforce`. **Absent means `report`.**

    REPORT-ONLY FIRST IS THE HOUSE RULE, and it is not caution for its own
    sake: a gate that starts refusing on the deploy that introduces it produces
    a reading -- "ladders refused: 41" -- that cannot distinguish a real
    integrity problem in the book from a direction rule written backwards. One
    slate of counts against an unchanged board settles that for free, and then
    `SYNDICATE_KALSHI_LADDER_MONOTONIC=1` turns the same code into a gate with
    no second change to review.

    So absent counts and stamps and refuses NOTHING: `matches` is byte-identical
    to a build without this check, and `reasons` gains no key.

    `off` is a real off switch -- the check does not run at all -- and is
    distinct from absent, which runs it and reports. Read per call rather than
    at import so the mode can move without a code deploy.
    """
    raw = str(os.environ.get("SYNDICATE_KALSHI_LADDER_MONOTONIC") or "").strip().lower()
    if raw in {"1", "true", "yes", "on", "enforce"}:
        return "enforce"
    if raw in {"0", "false", "no", "off"}:
        return "off"
    return "report"


def kalshi_join_sport_scope_mode() -> str:
    """`off` | `report` | `on`. **Absent means `report`.** `[2026-11-21, lane
    kalshi-join-sport-scope, user "Yes, build it"]`

    WHICH GAMES A KALSHI MARKET MAY RESOLVE ONTO. `_resolve_event` matched a
    market's club blob against EVERY game on the board, and the board is
    cross-sport. The sport only chose the club map. So a market whose own game
    is not on the board resolved `ok` onto another sport's game whose teams have
    the same names. Measured 11-21: live order `373a43d7`, a men's NCAAB bet
    (UC Irvine @ San Diego, tip 21:30Z), went to `KXNCAAWBGAME-26NOV21UCIUSD-UCI`,
    the WOMEN'S game (tip 03:00Z). With both games on the board the same market
    reads `ambiguous` and is refused, which loses the right bet. The quote fan-in
    already scopes by sport (`venue_quote_fanin._distinct_games(rows, sport)`);
    this is the order join catching up.

      off     no check at all: today's code path exactly.
      report  (absent, and any unknown value) today's resolution, byte-identical,
              PLUS a second match over the market's own sport's games wherever the
              answer could differ. A difference is stamped on the resolution as
              `sport_scope_would` and counted per build (`sport_scope` in the
              join's report; one `SPORT_SCOPE` log line). No bet changes.
      on      the market resolves only onto games of its own sport. A game whose
              sport is blank stays eligible, and so does every game when the
              market's sport is unknown. A BETTING CHANGE: it loads only in a
              betting-change window.

    Read per call, like the two switches above.
    """
    raw = str(os.environ.get("SYNDICATE_KALSHI_JOIN_SPORT_SCOPE") or "").strip().lower()
    if raw in {"1", "true", "yes", "on", "enforce"}:
        return "on"
    if raw in {"0", "false", "no", "off"}:
        return "off"
    return "report"


def _game_sport(game: Mapping[str, Any]) -> str:
    return str(game.get("sport") or "").strip().lower()


def _own_sport_games(
    games: Sequence[Mapping[str, Any]], sport: Any
) -> list[Mapping[str, Any]]:
    """The games a market of `sport` may resolve onto: its sport's, plus any blank.

    THE SAME VOCABULARY ON BOTH SIDES, MEASURED. Over every archived Kalshi order
    row on the fleet (11-21), the board row's `sport` and `sport_for_series` of
    its ticker's series agreed on 21,349 rows in 9 sports (soccer as `soccer`,
    women's college basketball as `wncaab`) and differed on 3, all the men's /
    women's NCAAB case this exists for. So an exact comparison is safe, and a
    game with no sport is kept rather than guessed at.
    """
    wanted = str(sport or "").strip().lower()
    if not wanted:
        return list(games)
    return [g for g in games if _game_sport(g) in ("", wanted)]


# Market-type tokens a soccer series ticker ends with. Longest first, because
# `KXLALIGA1HSPREAD` must not be cut at `SPREAD` and leave `KXLALIGA1H`.
_SERIES_MARKET_SUFFIXES = (
    "1HSPREAD", "1HTOTAL", "1HWINNER", "2HSPREAD", "2HTOTAL", "2HWINNER",
    "SPREAD", "TOTAL", "WINNER", "GAME", "1H", "2H",
)


def _series_family(series: Any) -> str:
    """`KXLALIGATOTAL` -> `KXLALIGA`. The COMPETITION, not the market type.

    This is the scope a Kalshi club code is unique within, and scoping is not
    cosmetic: measured 2026-09-01, `PAR` is Paris FC in Ligue 1 and Parma in
    Serie A; `LEV` Levante or Leverkusen; `GEN` Genoa or Genk; `TOR` Torino or
    Toronto. A soccer-wide code map bets on the wrong club.

    `KXBUNDESLIGA2GAME` -> `KXBUNDESLIGA2`, which is CORRECT and deliberate:
    Bundesliga 2 is a different competition with its own club set, and folding
    it into `KXBUNDESLIGA` would recreate exactly the collision this prevents.
    """
    text = str(series or "").strip().upper()
    for suffix in _SERIES_MARKET_SUFFIXES:
        if text.endswith(suffix) and len(text) > len(suffix):
            return text[: -len(suffix)]
    return text


# WHICH COMPETITION A SOCCER SERIES IS, BY EXACT FAMILY `[2026-10-20, lane
# kalshi-series-competition-identity]`.
#
# `kalshi_catalogue.sport_for_series` gives soccer to any series whose NAME
# CONTAINS a competition token, and discovery gives it to any series whose TITLE
# STARTS WITH a competition name. Both say "soccer" for contracts on games our
# board does not carry. Read from Kalshi's `/series` catalogue 2026-10-20:
#
#     KXSERIEAWGAME      'Serie A Femminile Game'          SERIEA in the name
#     KXEREDIVISIEWGAME  'Eredivisie Vrouwen Game'         EREDIVISIE
#     KXBUNDESLIGAWGAME  "German Women's Bundesliga Game"  BUNDESLIGA
#     KXUCLWGAME         "Champions League Women's Game"   KXUCL
#     KXBBLGAME          'Bundesliga Basketball Game'      title starts 'Bundesliga'
#     KXBBSERIEAGAME     'Italy Serie A Game' (basketball) SERIEA
#     KXBUNDESLIGA2GAME  'Bundesliga 2 Game'               BUNDESLIGA
#     KXLALIGA2GAME      'LaLiga 2 Game'                   LALIGA
#     KXUAEPLGAME        'UAE Pro League'                  EPL
#     KXMLSASTGAME       'MLS All Star Game'               MLS
#
# Women's clubs share their men's clubs' names, so `KXSERIEAWGAME` resolved
# onto men's Serie A games. Offline replay of this join on the fleet's
# 09-30..10-19 data (lane kalshi-maker-entry-paper): 70% of its decision
# instants sat more than 10pp off the sportsbook consensus fair, and its fills
# read as +103% "edge" -- the edge is the two prices describing different
# matches.
#
# THE FAMILY MUST BE THE COMPETITION EXACTLY. `_series_family` strips the market
# tail, and what is left must be a key here: `KXSERIEAW` is not `KXSERIEA`,
# `KXBUNDESLIGA2` is not `KXBUNDESLIGA`. An unknown family REFUSES -- it is
# never mapped to the competition whose name it contains. Values are pinned to
# the board's own `LEAGUE_DISPLAY_NAMES` by the competition-identity tests.
#
# `KXBUNDESLIGA2H` is Bundesliga's SECOND HALF, not Bundesliga 2: `_series_family`
# strips `2H` before `GAME`/`SPREAD` and the catalogue titles it '2nd Half
# Winner'. `KXBUNDESLIGA2SPREAD` keeps its `2` and refuses.
_SOCCER_COMPETITION_BY_FAMILY: dict[str, str] = {
    "KXEPL": "epl",
    "KXLALIGA": "la_liga",
    "KXBUNDESLIGA": "bundesliga",
    "KXSERIEA": "serie_a",
    "KXLIGUE1": "ligue_1",
    "KXMLS": "mls",
    "KXEREDIVISIE": "eredivisie",
    "KXEFLCHAMPIONSHIP": "championship",
    "KXBELGIANPL": "belgian_pro_league",
    "KXUCL": "ucl",
    "KXUEL": "uel",
    "KXUECL": "uecl",
}

# Match-market tails `_SERIES_MARKET_SUFFIXES` does not strip (`KXLALIGABTTS`,
# `KXUCLTEAMTOTAL`), every one read off Kalshi's soccer series 2026-10-20.
# Stripped here only, so the club-code scope `_series_family` defines is
# unchanged. Longest first. A tail not listed leaves the family unknown and the
# series REFUSES -- an allowlist, so a new tail fails closed. `AST`/`SOA` (player
# assists) are deliberately absent: `KXMLSAST` is the MLS ALL-STAR family.
_COMPETITION_TAILS = (
    "1HTEAMTOTAL", "2HTEAMTOTAL", "TEAMTOTAL", "FIRSTGOAL", "TCORNERS",
    "1HSCORE", "ANYGOAL", "CORNERS", "1HBTTS", "2HBTTS", "SCORE", "BTTS",
    "GOAL", "FTTS",
)

# NON-SOCCER SERIES THE CATALOGUE FILES UNDER A BOARD SPORT, by EXACT name.
# `sport_for_ticker` is a substring scan: `MLB` sits inside `KXMLBB` (Mobile
# Legends Bang Bang) and `NCAAB` inside `KXNCAABB` (college baseball), and
# discovery registers both because their titles end in 'Game'. Exact names, not
# prefixes: `KXNCAABBIG10` is the Big Ten MEN'S BASKETBALL tournament and is
# NCAAB.
_SERIES_OTHER_COMPETITION: dict[str, str] = {
    "KXMLBBGAME": "mobile_legends_esports",
    "KXNCAABBGAME": "college_baseball",
    "KXNCAABBSPREAD": "college_baseball",
    "KXNCAABBTOTAL": "college_baseball",
}


def soccer_competition_for_series(series: Any) -> str | None:
    """The board league a soccer series settles on, or None if it is not one."""
    text = str(series or "").strip().upper()
    for tail in _COMPETITION_TAILS:
        if text.endswith(tail) and len(text) > len(tail):
            text = text[: -len(tail)]
            break
    return _SOCCER_COMPETITION_BY_FAMILY.get(_series_family(text))


def series_competition_verdict(series: Any, sport: Any) -> str | None:
    """None when the series is a competition the board carries for `sport`;
    otherwise a short name for what it is instead. Per series, never per market
    family: `KXSERIEAGAME` passes while `KXSERIEAWGAME` refuses."""
    key = str(series or "").strip().upper()
    other = _SERIES_OTHER_COMPETITION.get(key)
    if other:
        return other
    if str(sport or "").strip().lower() == "soccer" and soccer_competition_for_series(key) is None:
        return "unrecognised_soccer_competition"
    return None


# "Real Madrid wins" -> "Real Madrid". Kalshi's own moneyline wording, the same
# one `kalshi_catalogue._MONEYLINE` reads; matched here only to harvest the
# NAME beside the ticker's code.
_WINS_TITLE = re.compile(r"^\s*(?P<team>.+?)\s+wins\s*\??\s*$", re.IGNORECASE)


def _scan_club_codes(
    markets: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, set[str]]]:
    """`{series_family: {CODE: {names Kalshi gave it}}}`. See `build_club_code_names`."""
    found: dict[str, dict[str, set[str]]] = {}
    for market in markets or ():
        if not isinstance(market, Mapping):
            continue
        ticker = str(market.get("ticker") or "").strip().upper()
        if not ticker or "-" not in ticker:
            continue
        code = ticker.rsplit("-", 1)[-1].strip()
        # `TIE` is the draw leg and names no club.
        if not code or code == "TIE" or not code.isalnum():
            continue
        title_match = _WINS_TITLE.match(str(market.get("title") or ""))
        if not title_match:
            continue
        name = title_match.group("team").strip()
        if not name:
            continue
        family = _series_family(market.get("series"))
        if not family:
            continue
        found.setdefault(family, {}).setdefault(code, set()).add(name)
    return found


def build_club_code_collisions(
    markets: Sequence[Mapping[str, Any]],
) -> dict[str, set[str]]:
    """`{series_family: {CODE, ...}}`: the codes `build_club_code_names` DROPS.

    Dropping a code from the family map is not enough on its own:
    `match_event_blob` then falls through to the GLOBAL soccer alias map, where
    `CEL` is Celta Vigo and `LEV` is Levante. In KXUEL `CEL` is Celtic AND Celje
    and `LEV` is Leverkusen AND Levski (measured 2026-10-15), so a Celtic v
    Feyenoord contract resolved onto our Celta Vigo v Feyenoord game. The venue
    has told us the code is ambiguous in this competition; `_resolve_event`
    refuses it rather than let the global map guess.
    """
    return {
        family: {code for code, names in codes.items() if len(names) > 1}
        for family, codes in _scan_club_codes(markets).items()
        if any(len(names) > 1 for names in codes.values())
    }


def build_club_code_names(
    markets: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, str]]:
    """`{series_family: {CODE: "Club Name"}}`, read from Kalshi's own markets.

    THE VENUE PUBLISHES THIS PAIRING AND WE WERE NOT READING IT. Every
    `KX<LEAGUE>GAME` event lists one market per club whose ticker SUFFIX is the
    club code and whose TITLE is "<Club> wins":

        KXLALIGAGAME-26SEP15ELCRMA-RMA   "Real Madrid wins"
        KXLIGUE1GAME-26SEP13STBPSG-STB   "Stade Brest 29 wins"

    So the code -> name map is DERIVED, never guessed and never hand-listed.
    Measured 2026-09-01 across 9 live soccer series: 176 clubs, and using the
    name as a second key lifts club resolution from **63% to 82%** against our
    existing alias map.

    DERIVED PER BUILD RATHER THAN STORED. A static table of 176 clubs is a
    snapshot that rots on promotion, relegation and every new Kalshi series,
    and nothing would report the rot. This reads the same market list the join
    is already iterating, so it is always the venue's current answer.

    SCOPED BY SERIES FAMILY -- see `_series_family` for the four measured code
    collisions that make a single soccer-wide map unsafe.

    A code whose league disagrees with itself is DROPPED, not resolved by
    order: two clubs claiming one code inside one competition is the ambiguity
    this module refuses everywhere else.
    """
    out: dict[str, dict[str, str]] = {}
    for family, codes in _scan_club_codes(markets).items():
        resolved = {
            code: next(iter(names))
            for code, names in codes.items()
            if len(names) == 1
        }
        if resolved:
            out[family] = resolved
    return out


def _event_segment(ticker: Any) -> str:
    """`KXUELGAME-26OCT22OFILEV-LEV` -> `26OCT22OFILEV`: the part every market of one game shares.

    The series prefix differs by market type (`KXUELGAME`, `KXUELTOTAL`) and the
    suffix by leg, but the middle segment -- date + club blob -- is the event. With
    the series FAMILY it keys one game across all of its markets.
    """
    parts = str(ticker or "").strip().upper().split("-")
    return parts[1] if len(parts) >= 3 else ""


def build_event_club_code_names(
    markets: Sequence[Mapping[str, Any]],
) -> dict[tuple[str, str], dict[str, str]]:
    """`{(series_family, event_segment): {CODE: "Club Name"}}`, per EVENT.

    The competition-wide map (`build_club_code_names`) must DROP a code two clubs
    share inside one competition -- KXUEL gives `LEV` to Leverkusen AND Levski and
    `CEL` to Celtic AND Celje -- and `_resolve_event` then refuses or, worse, the
    global alias map reads `LEV` as Levante. But every `KX*GAME` event lists its own
    legs: `KXUELGAME-26OCT22OFILEV-LEV` is titled "Leverkusen wins", and
    `KXUELGAME-26OCT22VIKLEV-LEV` "Levski Sofia wins". Inside ONE event the code has
    exactly one club, read from the venue, so the collision is resolved, not guessed.

    Measured 2026-10-19 (lane `kalshi-event-scoped-codes`): four KXUEL events
    (OFILEV, VIKLEV, CELRCC, CELRBS) were unresolvable for exactly this reason while
    each event's own markets named both clubs. A code given two names within one
    event is dropped here too.
    """
    found: dict[tuple[str, str], dict[str, set[str]]] = {}
    for market in markets or ():
        if not isinstance(market, Mapping):
            continue
        ticker = str(market.get("ticker") or "").strip().upper()
        segment = _event_segment(ticker)
        if not segment:
            continue
        code = ticker.rsplit("-", 1)[-1].strip()
        if not code or code == "TIE" or not code.isalnum():
            continue
        title_match = _WINS_TITLE.match(str(market.get("title") or ""))
        if not title_match:
            continue
        name = title_match.group("team").strip()
        family = _series_family(market.get("series"))
        if not name or not family:
            continue
        found.setdefault((family, segment), {}).setdefault(code, set()).add(name)
    out: dict[tuple[str, str], dict[str, str]] = {}
    for key, codes in found.items():
        resolved = {code: next(iter(names)) for code, names in codes.items() if len(names) == 1}
        if resolved:
            out[key] = resolved
    return out


def _resolve_event(
    market: Mapping[str, Any],
    board_rows: Sequence[Mapping[str, Any]],
    code_names: Mapping[str, Mapping[str, str]] | None = None,
    *,
    games: Sequence[Mapping[str, Any]] | None = None,
    memo: dict | None = None,
    collided: Mapping[str, set[str]] | None = None,
    event_names: Mapping[tuple[str, str], Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Which of our games this game-line market belongs to.

    `collided` (from `build_club_code_collisions`): a blob that opens or closes
    with a code its own series family gives to two clubs is REFUSED as
    ambiguous, even when the global alias map would resolve it, because that
    resolution is a guess the venue has already contradicted. Checked on the
    blob's ends of every club-code length (`kalshi_catalogue.club_code_lengths`),
    which can over-refuse a coincidental split and never under-refuse. Refusing
    is the direction that cannot lose money.

    `games` (from `_distinct_games(board_rows)`) and `memo` let the game-line
    branch resolve 6,000 markets without rescanning ~5,600 rows per market and
    re-matching the same event blob for every market of one game: py-spy on the
    fleet 2026-10-07 had that at 96% of a ~500 s join. The answer is a pure
    function of (blob, series family, sport, ticker start) over a fixed board,
    so the memo hands back a copy of the identical result.

    `event_names` (from `build_event_club_code_names`): the event's OWN code -> club
    pairing, applied ONLY to codes in `collided` for this family. Such a code is named
    from the event and exempt from the refusal -- the venue has said which club it is
    in THIS game -- and the resolved game must then contain every club so named.
    Events with no collided code, and `event_names=None`, resolve byte-identically."""
    from syndicate.features.shared.kalshi_catalogue import (
        club_code_lengths,
        event_blob_from_ticker,
        event_start_from_ticker,
        match_event_blob,
        sport_for_series,
    )

    blob = event_blob_from_ticker(market.get("ticker"))
    if not blob:
        return {"status": "no_match", "reason": "no_blob"}
    # The SPORT decides which club map resolves the codes -- `WSH` is the
    # Nationals in mlb and the Mystics in wnba, and resolving against the wrong
    # map is how a bet lands on the wrong league's game.
    sport = sport_for_series(market.get("series"))
    family = _series_family(market.get("series"))
    commence_hint = event_start_from_ticker(market.get("ticker"))
    family_collided = (collided or {}).get(family) if collided else None
    # Only the codes this competition gives to two clubs are settled from the event;
    # every other code resolves exactly as before (byte-identical).
    event_own = (event_names or {}).get((family, _event_segment(market.get("ticker")))) if event_names else None
    own_names = {c: n for c, n in (event_own or {}).items() if c in (family_collided or ())} or None
    # The sport-scope mode is part of the answer, so it is part of the memo key.
    scope_mode = kalshi_join_sport_scope_mode()
    key = (
        blob,
        family,
        sport,
        repr(commence_hint),
        tuple(sorted(own_names.items())) if own_names else None,
        scope_mode,
    )
    if memo is not None and key in memo:
        return dict(memo[key])
    if games is None:
        games = _distinct_games(board_rows)
    # Kalshi's own code -> name pairing for THIS COMPETITION only. Absent for
    # every sport that does not supply one, which leaves those resolutions
    # byte-identical to before.
    family_names = (code_names or {}).get(family) if code_names else None
    if own_names:
        family_names = {**(family_names or {}), **own_names}

    def _match(candidates: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Every resolution step, over one candidate game list.

        ONE BODY FOR BOTH LISTS, so the sport-scoped answer (`on`, and the
        `report` comparison) passes through the same two refusals as today's.
        """
        result = match_event_blob(
            blob,
            [dict(g) for g in candidates],
            sport=sport,
            code_names=family_names,
            # The ticker's own start stamp, in Eastern, converted through zoneinfo.
            # Used ONLY to separate an otherwise-ambiguous pair -- it never matches
            # a game on its own, because a slate has many simultaneous starts.
            commence_hint=commence_hint,
        )
        result.setdefault("sport", sport)
        if own_names and result.get("status") == "ok":
            # THE EVENT NAMED ITS CLUBS, SO THE MATCH MUST CONTAIN THEM. `match_event_blob`
            # still tries each raw code beside its name, and the global map reads a raw
            # `CEL` as Celta Vigo: without this check, lifting the collision refusal below
            # would let a Celtic contract land on a Celta Vigo game -- the 2026-10-15 defect
            # `build_club_code_collisions` exists for. Refuse rather than trust the code.
            from syndicate.features.shared.kalshi_catalogue import club_key

            matched = next(
                (g for g in candidates if str(g.get("event_id") or "") == str(result.get("event_id") or "")),
                None,
            )
            game_clubs = {club_key(sport, matched.get(side)) for side in ("home_team", "away_team")} if matched else set()
            named = {club_key(sport, name) for name in own_names.values()}
            if None in named or not named <= game_clubs:
                result = {
                    "status": "ambiguous",
                    "reason": "event_names_disagree_with_game",
                    "blob": blob,
                    "sport": sport,
                }
        if family_collided and result.get("status") == "ok":
            upper = str(blob).upper()
            # The same lengths `_splits` tries (`kalshi-five-char-codes`): a collided
            # 5-character code must be refused as surely as a 3-character one.
            lengths = club_code_lengths()
            ends = {upper[:n] for n in lengths} | {upper[-n:] for n in lengths}
            hit = sorted((ends & set(family_collided)) - set(own_names or ()))
            if hit:
                result = {
                    "status": "ambiguous",
                    "reason": "club_code_collides_in_series_family",
                    "blob": blob,
                    "codes": hit,
                    "sport": sport,
                }
        return result

    if scope_mode == "on" and sport:
        # ONLY THIS SPORT'S GAMES (and any with no sport). See
        # `kalshi_join_sport_scope_mode`.
        result = _match(_own_sport_games(games, sport))
    else:
        result = _match(games)
        if scope_mode == "report" and sport:
            would = _sport_scope_would(result, games, sport, _match)
            if would:
                result["sport_scope_would"] = would
    if memo is not None:
        memo[key] = dict(result)
    return result


def _sport_scope_would(
    result: Mapping[str, Any],
    games: Sequence[Mapping[str, Any]],
    sport: Any,
    match: Any,
) -> dict[str, Any] | None:
    """What `on` would resolve instead of `result`, or None when it agrees.

    ONLY TWO TODAY-ANSWERS CAN CHANGE, so only they pay for a second match:
      other_sport_game         `ok` onto a game of ANOTHER sport (the 11-21 order):
                               `on` refuses it, or finds the market's own game.
      ambiguous_across_sports  `ambiguous` on a board holding another sport's
                               games: `on` may find exactly one of its own.
    Narrowing the candidate list cannot turn `no_match` into a match. Nor can it
    move an `ok` that is already on a game of this sport (or of no sport).
    """
    wanted = str(sport or "").strip().lower()
    status = str(result.get("status") or "")
    matched_sport = None
    if status == "ok":
        event_id = str(result.get("event_id") or "")
        matched = next((g for g in games if str(g.get("event_id") or "") == event_id), None)
        matched_sport = _game_sport(matched) if matched is not None else ""
        if matched_sport in ("", wanted):
            return None
        kind = "other_sport_game"
    elif status == "ambiguous":
        if not any(_game_sport(g) not in ("", wanted) for g in games):
            return None
        kind = "ambiguous_across_sports"
    else:
        return None
    scoped = match(_own_sport_games(games, sport))
    if (scoped.get("status"), scoped.get("event_id")) == (result.get("status"), result.get("event_id")):
        return None
    return {
        "kind": kind,
        "status": scoped.get("status"),
        "event_id": scoped.get("event_id"),
        "today_event_sport": matched_sport,
    }


def _distinct_games(board_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """One entry per event_id, first row wins: what `_resolve_event` matches against."""
    # DISTINCT GAMES ONLY. The board carries one row per market per game, so
    # feeding every row in would make an ordinary slate look ambiguous.
    seen: dict[str, dict[str, Any]] = {}
    for row in board_rows:
        event_id = str(row.get("event_id") or "")
        if event_id and event_id not in seen:
            seen[event_id] = {
                "event_id": event_id,
                "home_team": row.get("home_team"),
                "away_team": row.get("away_team"),
                # CARRIED FOR THE DOUBLEHEADER SPLIT. Both halves share a team
                # pair, so the pair alone is `ambiguous` and the contract is
                # lost; the start time is what separates them. Omitting this is
                # how the first version of that fix shipped INERT -- the matcher
                # was correct and the caller handed it nothing to decide on.
                "commence_time": row.get("commence_time"),
                # CARRIED FOR THE SPORT SCOPE (`kalshi_join_sport_scope_mode`).
                # `match_event_blob` returns only event_id and the two team
                # names, so this key cannot reach a resolution by itself.
                "sport": row.get("sport"),
            }
    return list(seen.values())


def _row_market(row: Mapping[str, Any]) -> str:
    """A board row's market in the join's ONE vocabulary: base name, no segment.

    THE BOARD SPELLS A SEGMENT MARKET TWO WAYS and both are live. Production
    order rows carry the split form -- `market='totals'`, `segment='first5'` --
    which is the pair `segment_market_keys('mlb')` produces when quotes come
    back, and which `bet_status_mlb` names explicitly. Older rows and several
    fixtures carry the fused form, `market='totals_1st_5_innings'`, with no
    `segment` field at all.

    `segment_for_board_row` ALREADY reads the segment out of either spelling.
    So keeping the suffix in the market as well counted the same fact twice: the
    key carried `first5` in its segment slot AND `_1st_5_innings` in its market
    slot, and a row that said it one way could never meet a row -- or a contract
    -- that said it the other.

    Stripping it here, in the one place all three key builders share, is what
    keeps that from becoming a fourth spelling. The segment is not lost: it is
    carried by `segment_for_board_row` in `_row_key` and compared by
    `_segments_agree`, from the row's own field or its suffix, whichever it has.

    THIS WIDENS WHAT THE INDEX PAIRS, ON PURPOSE, AND THE GUARD IS WHY THAT IS
    SAFE. A `totals_q1` row now lands in the same index slot as a full-game
    `totals` row at the same line, where before the spelling kept them apart by
    accident. `_segments_agree` refuses the pairing on the segment, which is the
    check that was ADDED for exactly this after five orders went onto full-game
    contracts on 2026-08-28 -- a real predicate rather than a name collision
    that happened not to occur.
    """
    from syndicate.features.shared.market_keys import canonical_market_key
    from syndicate.features.shared.market_segments import (
        base_market_for_alternate,
        split_segment_market_key,
    )

    raw = str(row.get("market") or "").strip().lower()
    sport = row.get("sport")
    split = split_segment_market_key(sport, raw)
    if split is not None:
        raw = split[1]
    else:
        raw = canonical_market_key(sport, raw) or raw
    # THE ALTERNATE SUFFIX COMES OFF TOO, and for the same reason the segment
    # suffix does: it is not part of the bet's identity. `totals_alt / 4.5 /
    # over` and `totals / 4.5 / over` on one event and segment are one wager
    # that two feeds priced -- see `base_market_for_alternate`, which carries
    # the argument and the counter-examples that must KEEP refusing.
    #
    # Measured 2026-09-06: without this, Kalshi's F5 spread series could not
    # execute at all. It lists exactly two strikes, 1.5 and 2.5; the board's
    # main-line `first5` spread rows sat at 0.5/0.5/1.0 and every row at 1.5 or
    # 2.5 was an `_alt` row the index refused to consider.
    return base_market_for_alternate(raw) or raw


def _event_key(row: Mapping[str, Any]) -> tuple[str, str, float] | None:
    """A game line's identity: (event, market, line). No player involved.

    Canonicalised through `market_keys` like `_board_key`, so both indexes
    speak one vocabulary -- a second spelling here is how the two would drift.
    """
    event_id = str(row.get("event_id") or "").strip()
    if not event_id:
        return None
    market = _row_market(row)
    try:
        line = float(row.get("line"))
    except (TypeError, ValueError):
        # A moneyline has no line. Keyed at 0.0 so it is reachable rather than
        # dropped -- `h2h` rows genuinely carry no number.
        line = 0.0
    if line != line:
        # NaN IS "NO LINE" TOO. NHL h2h rows on the fleet shortlist carry
        # `line: NaN` (measured 2026-10-15), and a NaN key never compares equal,
        # so those rows looked indexed and could never be reached.
        line = 0.0
    return (event_id, market, line)


def _side_for_team(
    team: Any, resolution: Mapping[str, Any], *, sport: Any = None
) -> str | None:
    """Is `team` the away or the home side of this resolved game? None if unsure.

    Through `team_aliases`, because Kalshi writes "Texas" where the board
    writes "TEX" -- and because a club resolver that disagrees with the one the
    event matcher used would put the two halves of the same join on different
    vocabularies.

    None is the important return. A market naming a club we cannot place is
    refused, never assigned positionally: guessing which side a name refers to
    is a bet on the wrong team half the time, at a price that looks confident.
    """
    # `club_key`, not `canonical_team`: the same resolver `match_event_blob`
    # placed this game with, and identical to `canonical_team` for every sport
    # but NCAAF, where it also reaches FCS clubs and Kalshi's "St." spelling
    # (118 of 254 Kalshi NCAAF names unresolved by `canonical_team`, 2026-10-16).
    # The answer is still bounded to this game's two clubs below.
    try:
        from syndicate.features.shared.kalshi_catalogue import club_key
    except Exception:
        return None

    away = club_key(sport, resolution.get("away_team"))
    home = club_key(sport, resolution.get("home_team"))
    if not away or not home:
        return None

    named = club_key(sport, team)
    if named:
        if named == away and named != home:
            return "away"
        if named == home and named != away:
            return "home"
        return None

    # KALSHI NAMES THE CITY. Titles say "Texas wins by over 3.5 runs", and the
    # club map carries tri-codes and full names -- `canonical_team("mlb",
    # "Texas")` is None, so an exact resolver refuses every team-named game
    # line. Measured: `team_side_unresolved` on all of them.
    #
    # So a city or nickname is matched as a TOKEN SUBSET of the full club name
    # ("texas" within "texas rangers"), and only against the two clubs already
    # resolved for THIS game -- never against the league. That bound is what
    # keeps it safe: the candidate set is two, and both are known to be playing
    # each other.
    #
    # AMBIGUITY REFUSES. "Chicago" is inside both "chicago cubs" and "chicago
    # white sox", so on a Cubs-White Sox game it names neither side. Returning
    # a guess there is a bet on the wrong team half the time, at a price that
    # looks confident.
    wanted = set(str(team or "").strip().lower().split())
    if not wanted:
        return None
    hits = [
        side
        for side, full in (("away", away), ("home", home))
        if wanted and wanted.issubset(set(str(full).split()))
    ]
    if not hits:
        from syndicate.features.shared.kalshi_catalogue import city_initial_names_on

        words = str(team or "").strip().lower().split()
        if city_initial_names_on() and len(words) >= 2 and len(words[-1]) == 1:
            # 'Los Angeles L': the city as a token subset, plus one more name token starting with the initial.
            city, initial = set(words[:-1]), words[-1]
            hits = [
                side
                for side, full in (("away", away), ("home", home))
                if city.issubset(set(str(full).split()))
                and any(tok.startswith(initial) for tok in set(str(full).split()) - city)
            ]
    return hits[0] if len(hits) == 1 else None


def normalize_person(value: Any) -> str:
    """Same normalisation MLB's own name matching uses (accents folded, cased
    down, whitespace collapsed) rather than a third private variant -- two
    normalisers that disagree on one name is a silent mismatch nobody sees."""
    text = " ".join(str(value or "").strip().lower().split())
    folded = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in folded if not unicodedata.combining(ch))
    # Punctuation varies between feeds ("Jr.", "O'Neill"); drop it rather than
    # let a period decide whether a bet matches.
    return re.sub(r"[^a-z0-9 ]", "", stripped).strip()


def _board_key(row: Mapping[str, Any]) -> tuple[str, str, float] | None:
    """The board row's identity, in the CANONICAL market vocabulary.

    Canonicalised here rather than matched against a list of aliases, because
    `market_keys` already knows that `pitcher_strikeouts` and `strikeouts` are
    the same market (`#224`). Both sides of the join therefore speak one
    vocabulary and the aliases live in the module that owns them -- an alias
    tuple in this file was a second place for the two to drift apart, which is
    the whole failure this join exists to avoid.

    Falls back to the raw name when the vocabulary does not know it: an
    unrecognised market keys on itself rather than being dropped, so a market we
    have no entry for can still match one Kalshi spells identically.
    """
    market = _row_market(row)
    player = normalize_person(row.get("player_name"))
    try:
        line = float(row.get("line"))
    except (TypeError, ValueError):
        # A DOUBLE-DOUBLE HAS NO LINE (`kalshi_catalogue.NBA_DOUBLES_ENV`, absent = off): keyed at None, which is what
        # the catalogue's verdict carries. Every other line-less prop row stays unindexed, as before.
        if row.get("line") is None and market in _doubles_markets_on():
            line = None
        else:
            return None
    if not market or not player:
        return None
    return (market, player, line)


def _doubles_markets_on() -> frozenset:
    from syndicate.features.shared.kalshi_catalogue import NBA_DOUBLES_MARKETS, nba_doubles_on

    return NBA_DOUBLES_MARKETS if nba_doubles_on() else frozenset()


def _as_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return None if parsed != parsed else parsed


def _key_line(value: Any) -> tuple[bool, float | None]:
    """A line for the resolver key: `(ok, line)`.

    **A MONEYLINE HAS NO LINE, AND REFUSING IT MADE KALSHI h2h UNPLACEABLE.**

    MEASURED 2026-08-25 14:57:34Z, on a live Kalshi order:

        h2h · Texas Rangers @ Chicago White Sox  +108
        OrderBuildError: no_live_price: None

    The trailing `None` is `request.venue_ticker`. Both key functions did
    `float(match.get("line"))` inside a `try` and returned None on TypeError, so
    an h2h -- whose line legitimately IS None -- was never indexed, no ticker was
    ever stamped, and `_kalshi_price_for` refused for want of one. Not a data
    gap: the market was matched and priced, and only the key could not hold it.

    None is now a VALUE in the key rather than a refusal, which is safe here for
    a reason that was not true before `#547`: the tuple leads with `event_id`, so
    `(evt, "h2h", "", None, "home")` names exactly one bet. Without the game it
    would have been the collision that stamped a BAL@STL slug on a CIN@SF row.

    An UNPARSEABLE line is still a refusal, and that distinction is the point: a
    market that has no line and a market whose line we could not read are
    different facts, and only the first is safe to key.

    Returns `(ok, line)`. `ok=False` means the caller must refuse -- NOT a NaN
    sentinel, which was the first attempt here and is wrong: a module-level
    `float("nan")` is ONE object, and a dict lookup compares by identity before
    equality, so two rows with unreadable lines would have matched each other.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return (True, None)
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return (False, None)
    # NaN is how some feeds spell "no line" (NHL h2h rows, 2026-10-15). As a key
    # it matches nothing, not even another NaN, so it is the same value as None.
    # An unparseable string still refuses above.
    return (True, None) if parsed != parsed else (True, parsed)


def _team_totals_on() -> bool:
    from syndicate.features.shared.kalshi_catalogue import any_team_totals_on

    return any_team_totals_on()  # NBA `SYNDICATE_KALSHI_TEAM_TOTALS` or NHL `SYNDICATE_KALSHI_NHL_TEAM_TOTALS`


def _subject_slot(market: Any, player_name: Any, team: Any) -> str:
    """The key's subject: the player, or -- for a TEAM TOTAL while `SYNDICATE_KALSHI_TEAM_TOTALS` is on -- the club.

    Without the club, both clubs' team totals at one line share a key and the resolver keeps whichever was written
    last: a Phoenix row priced with Houston's contract. Off, the slot is exactly what it always was.
    """
    if (not str(player_name or "").strip() and str(market or "").strip().lower() in _LADDER_AMBIGUOUS_MARKETS
            and _team_totals_on()):
        return normalize_person(team)
    return normalize_person(player_name)


def _match_key(match: Mapping[str, Any]) -> tuple[str, str, str, float, str, str] | None:
    """The identity the join matched on. Shared by both resolvers ON PURPOSE.

    Two resolvers keyed by two slightly different tuples would pair a row with
    one venue's price and another venue's contract -- a bet placed at a price
    that was never quoted for it.

    **THE GAME IS IN THE KEY.** It was not, and Polymarket -- which had copied
    this module's shape -- stamped a BAL@STL slug onto a CIN@SF position and a
    PIT@SD slug onto a TEX@CWS one (measured 2026-08-25 14:57:34Z). Without
    `board_event_id`, `("totals", "", 8.5, "over")` is one key for every 8.5
    total on the slate and the index keeps whichever game was written last.

    Kalshi has not yet produced that failure for two reasons, NEITHER of which
    is a guard: its board join currently supplies only player props, whose
    `player_name` happens to identify a game; and the `float(line)` below
    returns None for an h2h with no line, so moneylines are not indexed at all.
    The 171 game series registered on 2026-08-25 would have removed both
    accidents at once.

    **THAT PARAGRAPH IS STALE AND THE ACCIDENT IT RELIED ON IS GONE.** This join
    supplies game TOTALS now, and on 2026-08-28 the same class of omission --
    `segment` missing from the key rather than the game -- put five orders on
    full-game contracts that were priced as three- and five-inning bets, $7.08
    of real money. `segment` is now in both tuples. Left in place as the record
    of a reassurance that expired without anyone noticing, which is the reason
    the correction sits here rather than replacing it.

    A record with no event id returns None and is never indexed -- an empty
    string would rebuild the same collision under a different spelling, and not
    indexed means no order, which is the direction that fails safe.

    **THE MARKET NAME IS TAKEN VERBATIM HERE AND CANONICALISED IN `_row_key`.**
    That asymmetry is deliberate and load-bearing: a match's `market` is
    `verdict["market"]`, which the join has already canonicalised, while a board
    row carries whatever the board spells it (`pitcher_strikeouts` where the
    canonical key is `strikeouts`). Canonicalising twice would be harmless;
    canonicalising NEITHER side would pair `pitcher_strikeouts` with nothing.
    Stated because a fixture built with a board-shaped market name resolves to
    None here and looks like a key bug rather than a fixture that does not
    match what the join emits.
    """
    from syndicate.features.shared.kalshi_catalogue import segment_for_series

    event_id = str(match.get("board_event_id") or "").strip()
    if not event_id:
        return None
    ok, line = _key_line(match.get("line"))
    if not ok:
        return None
    # WHICH PORTION OF THE GAME THIS CONTRACT SETTLES ON. An unrecognised series
    # returns None and is NOT indexed -- the same fail-safe direction the
    # missing-event-id branch above takes, and for the same reason: not indexed
    # means no order, which is the direction that cannot lose money.
    segment = segment_for_series(match.get("series"))
    if segment is None:
        return None
    return (
        event_id,
        str(match.get("market") or "").strip().lower(),
        _subject_slot(match.get("market"), match.get("player_name"), match.get("board_team")),
        line,
        str(match.get("board_side") or "").strip().lower(),
        segment,
    )


def _row_key(row: Mapping[str, Any]) -> tuple[str, str, str, float, str, str] | None:
    """The board row's side of `_match_key`. The two must stay one shape.

    A board row's game is `event_id`; a match carries the same value under
    `board_event_id` because that is what the join copied off the row.
    """
    event_id = str(row.get("event_id") or "").strip()
    if not event_id:
        return None
    ok, line = _key_line(row.get("line"))
    if not ok:
        return None
    # ABSENT MEANS FULL GAME, which is what every board row without an explicit
    # segment has always meant. Stated rather than implied, because the whole
    # defect was an implied value nobody checked.
    from syndicate.features.shared.kalshi_catalogue import segment_for_board_row

    segment = segment_for_board_row(row)
    return (
        event_id,
        _row_market(row),
        _subject_slot(_row_market(row), row.get("player_name"), row.get("team")),
        line,
        str(row.get("side") or "").strip().lower(),
        segment,
    )


def _ladder_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str] | None:
    """The rungs of one ladder: `_row_key` with the LINE taken out.

    That is the point of it. `_row_key` IS this file's statement of what a bet
    is; a ladder is the set of bets that differ only in the line, so removing
    exactly that one field gives the grouping without inventing a second
    vocabulary that could drift from the first.

    Keeping every other field is load-bearing:

    * `event_id` -- two games' totals are not one ladder.
    * `player` -- Tatis's hits rungs and Machado's must not sort together.
      Polymarket paid for this one already; the note lives on `_lkey` there.
    * `side` -- `over` and `under` run in opposite directions, so a merged
      ladder would be non-monotonic by construction.
    * `segment` -- a first-5-innings `over 4.5` is not a rung of the full-game
      ladder; `_row_market` strips the segment from the market name, so without
      this the two would sort into one.

    None when the row cannot be keyed at all, when its side has no direction
    (an `h2h` row is `home`/`away` with no line -- `_row_key` returns a None
    line for it, and that is caught by the caller), or when the market is one
    whose subject this key cannot name -- see `_LADDER_AMBIGUOUS_MARKETS`.
    """
    key = _row_key(row)
    if key is None:
        return None
    event_id, market, player, _line, side, segment = key
    if side not in _LADDER_SIDE_DIRECTION:
        return None
    if market in _LADDER_AMBIGUOUS_MARKETS:
        return None
    return (event_id, market, player, side, segment)


def _row_price(row: Mapping[str, Any]) -> float | None:
    """The best book price on a board row, or None. American odds.

    `quote.best_any_book.price` -- NOT `quote.american`, which this row shape
    does not carry: measured over 553 production shortlist rows, `american` was
    absent on all 553 and `best_any_book` present. Keyed to the field the record
    STORES, which is a rule this repo has already paid for twice.
    """
    quote = row.get("quote")
    if not isinstance(quote, Mapping):
        return None
    best = quote.get("best_any_book")
    if not isinstance(best, Mapping):
        return None
    try:
        return float(best.get("price"))
    except (TypeError, ValueError):
        return None


def _collapse_duplicate_bets(
    board_rows: Sequence[Mapping[str, Any]],
) -> tuple[list[Mapping[str, Any]], int]:
    """One row per BET, so a contract cannot pair with the same wager twice.

    WHY THIS IS REQUIRED BY THE ALT COLLAPSE, and why it is not optional. Once
    `_row_market` stops distinguishing `totals_alt` from `totals`, a main-line
    row and an alternate row for the same event/line/side/segment become the
    SAME KEY. `by_key`/`by_event` hold LISTS and the join iterates every
    candidate, so without this the contract would produce TWO match records --
    two board rows, both stakeable, both resolving to the same ticker. That is
    DOUBLE EXPOSURE on one bet, not a cosmetic duplicate.

    (The scope for this change described the hazard as "whichever row the index
    happens to keep". That was wrong, and reading the iteration before writing
    the code is what caught it. An arbitrary pick would have been the harmless
    version.)

    `_row_key` is used as the identity because it already IS the bet:
    event, canonical market, player, line, side, segment. A row it cannot key
    (no event id, no numeric line) is passed through untouched rather than
    collapsed against something -- the same fail-safe direction `_match_key`
    takes, since not-indexed means no order.

    THE TIE-BREAK IS PRICE, AND IT IS DECLARED RATHER THAN INCIDENTAL. The
    surviving row is the one with the better American price for that side --
    real price shopping, worth `+0.74`/`+2.43` ROI points on this platform.
    Measured 2026-09-06, the single collision on a 553-row slate held
    `ev_pct` `+3.48` against `-0.37` for one bet, so "whichever came first"
    would have decided a 3.85-point swing by list order. Missing price loses to
    a present one; an exact tie keeps the MAIN line over the alternate, which is
    deterministic and favours the deeper book.
    """
    seen: dict[tuple[str, str, str, float, str, str], int] = {}
    out: list[Mapping[str, Any]] = []
    collisions = 0
    for row in board_rows:
        key = _row_key(row)
        if key is None:
            out.append(row)
            continue
        prior = seen.get(key)
        if prior is None:
            seen[key] = len(out)
            out.append(row)
            continue
        incumbent = out[prior]
        # ONLY THE COLLISION THIS CHANGE CREATES, and this bound is deliberate.
        #
        # Rows whose RAW market names are already identical were colliding
        # before the alt collapse existed and are a DIFFERENT, pre-existing
        # condition -- measured 2026-09-06: 10 of them on a 553-row MLB slate,
        # every one a full-game PLAYER PROP (`batter_rbis` x4,
        # `batter_total_bases` x3, `batter_hits_runs_rbis` x2, `batter_hits`).
        # Collapsing those would silently change the prop book, which is this
        # venue's largest surface by order count, on the back of a change scoped
        # to alternate LINES. They are left exactly as they were and reported
        # separately; whoever picks that up needs to establish whether two rows
        # for one prop are two BOOKS (keep both, price-shop) or a duplication
        # defect (fix upstream), and that is not answerable from here.
        if str(row.get("market") or "").strip().lower() == str(
            incumbent.get("market") or ""
        ).strip().lower():
            out.append(row)
            continue
        collisions += 1
        if _better_row(row, incumbent):
            out[prior] = row
    return out, collisions


def _better_row(challenger: Mapping[str, Any], incumbent: Mapping[str, Any]) -> bool:
    """Should `challenger` replace `incumbent` for the same bet? See the caller."""
    from syndicate.features.shared.market_segments import base_market_for_alternate

    a, b = _row_price(challenger), _row_price(incumbent)
    if a is not None and b is not None:
        if a != b:
            # American odds: the larger number pays the bettor more, on both
            # sides of zero (+150 beats -110 beats -550).
            return a > b
    elif a is not None or b is not None:
        return a is not None
    # Equal prices, or neither priced: keep the MAIN line.
    challenger_is_alt = base_market_for_alternate(
        str(challenger.get("market") or "").strip().lower()
    ) is not None
    incumbent_is_alt = base_market_for_alternate(
        str(incumbent.get("market") or "").strip().lower()
    ) is not None
    return incumbent_is_alt and not challenger_is_alt


def _segments_agree(row: Mapping[str, Any], verdict: Mapping[str, Any]) -> bool:
    """Does this board row cover the same portion of the game as this contract?

    The board row's `segment` is what we intend to BET; the series' segment is
    what the contract SETTLES on. They must be the same bet.

    `verdict["series"]` rather than `market["series"]`: `classify_market`
    already normalised it (`.strip().upper()`), and it is the value the record
    carries. An earlier version of this fix stamped `market.get("series")` into
    the record as a SECOND key of the same name -- redundant, raw rather than
    normalised, and it won only by being last in the dict literal.

    An unrecognised series returns None from `segment_for_series` and is refused
    here. That is narrower than it looks: unmapped defaults to `full`, so only a
    series carrying a segment MARKER we cannot map reaches None.
    """
    from syndicate.features.shared.kalshi_catalogue import (
        segment_for_board_row,
        segment_for_series,
    )

    contract = segment_for_series(verdict.get("series"))
    if contract is None:
        return False
    return segment_for_board_row(row) == contract


def kalshi_ticker_resolver(matches: Sequence[Mapping[str, Any]]):
    """Board row -> the Kalshi CONTRACT to buy, or None.

    Separate from the price resolver rather than folded into its return type: a
    function that returns either a float or a dict is a function every caller
    has to test the shape of, and the one caller that forgets places an order
    priced by a dict.

    THE TICKER IS THE THING MONEY IS SPENT ON. It is stamped at decision time
    and carried on the order, so the contract we priced and the contract we buy
    are recorded as the same object rather than re-derived later from a
    catalogue that may have moved.
    """
    index: dict[tuple[str, str, float, str], str] = {}
    for match in matches:
        key = _match_key(match)
        ticker = str(match.get("ticker") or "").strip()
        if key is None or not ticker:
            continue
        index[key] = ticker

    def resolve(row: Mapping[str, Any]) -> str | None:
        key = _row_key(row)
        return index.get(key) if key else None

    return resolve


def kalshi_price_resolver(matches: Sequence[Mapping[str, Any]]):
    """A resolver `venue_scope` can price from: board row -> Kalshi's own price.

    THE SEAM THAT MAKES PAPER2 REAL. Until now paper2 priced Kalshi from
    `quote.book_prices["kalshi"]`, which is OddsAPI's view -- game lines only,
    and the reason every coverage figure in this thread was about the aggregator
    rather than the venue. This prices from what Kalshi is actually quoting.

    KEYED BY `_match_key` / `_row_key`, THE SHARED FUNCTIONS -- not by a copy.

    This built its key INLINE while the ticker resolver called `_match_key`,
    and the docstring here claimed they were "the same identity the join
    matched on". They were the same tuple only for as long as nobody edited one
    of them. Adding the game to `_match_key` moved the ticker resolver and left
    this behind, and a test asking both for the same row got a CIN@SF contract
    priced at BAL@STL's number -- which is precisely the failure `_match_key`'s
    own docstring says the sharing exists to prevent, produced by the sharing
    not actually being shared.

    One function, two callers. The `canonical_market_key` normalisation on the
    row side comes along with it, which this copy also lacked.
    """
    index: dict[tuple[str, str, str, float, str], float] = {}
    for match in matches:
        key = _match_key(match)
        price = match.get("kalshi_american")
        if key is None or price is None:
            continue
        index[key] = float(price)

    def resolve(row: Mapping[str, Any]) -> float | None:
        key = _row_key(row)
        return index.get(key) if key else None

    resolve.market_count = len(index)  # type: ignore[attr-defined]
    return resolve


def _classify(market):
    """`classify_market`, restated in the BOARD's market vocabulary.

    THE TWO SIDES OF THIS JOIN NAME A SEGMENT MARKET DIFFERENTLY, and until
    2026-09-05 they never met. `classify_market` reads Kalshi's title grammar
    ("First 5 innings: Over 6.5 runs") and returns OddsAPI's REQUEST spelling,
    `totals_1st_5_innings`. A board row for the same bet carries
    `market='totals'` with `segment='first5'` in its own field -- that pair is
    literally what `segment_market_keys('mlb')` maps the request key onto when
    the quotes come back. So the contract said `totals_1st_5_innings`, the row
    said `totals`, and `_event_key`'s index lookup missed.

    THAT MISS HAPPENS BEFORE `_segments_agree` RUNS, which is why registering
    `KXMLBF5TOTAL` alone would have shipped inert. The segment guard can only
    refuse a pairing the index actually produced; it cannot create one.

    Normalised HERE rather than in `classify_market` for two reasons. It is the
    single choke point -- both call sites go through it and everything
    downstream reads `verdict["market"]` -- and `classify_market`'s suffixed key
    is the right answer for its other callers, which count coverage per OddsAPI
    market key and would silently start double-counting `totals` if this moved
    upstream.

    THE SEGMENT IS NOT LOST BY STRIPPING THE SUFFIX. It is carried by
    `segment_for_series(verdict["series"])`, which is what `_match_key` keys on
    and what `_segments_agree` compares -- one source, the series, rather than a
    suffix that only some contracts spell. A market this does not recognise is
    returned EXACTLY as classified: `split_segment_market_key` answers None for
    a non-segment key, and mapping that onto `full` would be the papering-over
    its own docstring refuses.
    """
    from syndicate.features.shared.kalshi_catalogue import classify_market
    from syndicate.features.shared.market_segments import split_segment_market_key

    verdict = classify_market(market)
    if verdict.get("status") != "ok":
        return verdict
    split = split_segment_market_key(verdict.get("sport"), verdict.get("market"))
    if split is None:
        return verdict
    _segment, board_market = split
    # A COPY, not a mutation. `classify_market`'s result is handed to other
    # readers in the same build and rewriting it in place would change what they
    # see from a function they called themselves.
    restated = dict(verdict)
    restated["market"] = board_market
    # The suffixed key kept under its own name, because the refusal counters and
    # the coverage audits are keyed on what Kalshi's title actually said, and a
    # silent rename would make a segment market indistinguishable from the
    # full-game one in every diagnostic this join prints.
    restated["oddsapi_market_key"] = verdict.get("market")
    return restated


def join_kalshi_to_board(
    kalshi_markets: Sequence[Mapping[str, Any]],
    board_rows: Sequence[Mapping[str, Any]],
    *,
    selected_date: str | None = None,
) -> dict[str, Any]:
    """Pair each Kalshi market with the board row for the same bet.

    Returns matches plus a named reason for every market that did not pair, so
    "Kalshi has nothing we bet" and "our join is broken" can never share a
    number -- which is the failure mode that produced `#505`.

    **`selected_date` KEEPS THE JOIN INSIDE ONE SLATE.** Kalshi's open markets
    span several days ahead; the board is built for one date. Measured
    2026-08-23T04:22Z: Kalshi was quoting tomorrow's MLB while the board had
    rolled to European soccer, so the join saw 132 markets and 421 rows with
    nothing in common -- correct, but only by luck of the vocabularies not
    overlapping. A starting pitcher with the same strikeout line on two
    different days WOULD have matched the wrong game and been priced
    confidently. Same class as `clv_join`'s arrow-of-time check: a pairing that
    looks well-formed and joins two unrelated instants.

    Absent, the check is skipped rather than guessed at -- a caller that does
    not know the slate date should get the old behaviour, not a silent filter.
    """
    from syndicate.features.shared.kalshi_catalogue import GRAMMAR_TEAM_SPREAD

    by_key: dict[tuple[str, str, float], list[Mapping[str, Any]]] = {}
    # A SECOND INDEX, keyed by GAME rather than by player. A game line has no
    # player to key on, so `by_key`'s (market, player, line) cannot reach it --
    # the player slot would be empty for every row and every market.
    by_event: dict[tuple[str, str, float], list[Mapping[str, Any]]] = {}
    board_rows, alt_main_collisions = _collapse_duplicate_bets(board_rows)
    for row in board_rows:
        key = _board_key(row)
        if key is not None:
            by_key.setdefault(key, []).append(row)
        event_key = _event_key(row)
        if event_key is not None:
            by_event.setdefault(event_key, []).append(row)

    matches: list[dict[str, Any]] = []
    reasons: dict[str, int] = {}
    unmatched_samples: list[dict[str, Any]] = []
    # Blobs already sampled, so the bounded sample spends its slots on distinct
    # club codes rather than on repeat markets from one game.
    unmatched_blobs: set[str] = set()
    # Titles the catalogue could not read, one per series -- the grammar work
    # list. Series already sampled, for the same reason blobs are deduplicated.
    unreadable_titles: list[dict[str, Any]] = []
    unreadable_series: set[str] = set()
    # Complete, not sampled: which series refuse and how many each.
    unreadable_by_series: dict[str, int] = {}
    # Series refused as another competition, by series: `{series: {"as": what
    # it is, "n": markets}}`.
    competition_refused_by_series: dict[str, dict[str, Any]] = {}

    # DOUBLEHEADER RESOLUTIONS, counted so the fix can be VERIFIED FROM THE LOGS.
    #
    # The commence-time split shipped 2026-09-04 and could not be verified that
    # day: the only doubleheader contracts on the board were `KXMLBF5SPREAD`,
    # a series with no sport mapping, so they could never have resolved and
    # their disappearance from `unmatched_events` was them SETTLING, not
    # matching. A previous version of the same fix had already shipped INERT, so
    # "deployed and plausible" is specifically not good enough here.
    #
    # `> 0` on any future slate is the verification. `0` alongside a board that
    # HAS a duplicate team-pair is the fix still not working.
    doubleheader_resolved = 0
    # Props restricted to their ticker's own game (see REASON_PROP_GAME_UNRESOLVED).
    prop_game_resolved = 0

    # THE SPORT SCOPE'S OWN COUNTS (`kalshi_join_sport_scope_mode`), per MARKET,
    # with one sample per distinct blob. Reported in every mode, `off` included,
    # so the mode itself is a reading. In `report` they are the population `on`
    # would change, counted before anyone turns it on.
    sport_scope_mode = kalshi_join_sport_scope_mode()
    sport_scope_by_kind: dict[str, int] = {}
    sport_scope_samples: list[dict[str, Any]] = []
    sport_scope_blobs: set[str] = set()

    def _count_sport_scope(market: Mapping[str, Any], resolution: Mapping[str, Any]) -> None:
        would = resolution.get("sport_scope_would")
        if not isinstance(would, Mapping):
            return
        kind = str(would.get("kind") or "")
        sport_scope_by_kind[kind] = sport_scope_by_kind.get(kind, 0) + 1
        blob = str(resolution.get("blob") or "")
        if blob not in sport_scope_blobs and len(sport_scope_samples) < 8:
            sport_scope_blobs.add(blob)
            sport_scope_samples.append(
                {
                    "ticker": market.get("ticker"),
                    "sport": resolution.get("sport"),
                    "kind": kind,
                    "today": resolution.get("status"),
                    "today_event": resolution.get("event_id"),
                    "today_event_sport": would.get("today_event_sport"),
                    "on": would.get("status"),
                    "on_event": would.get("event_id"),
                }
            )

    # `segment_for_board_row` is imported here rather than at module scope to
    # match how `_segments_agree` and `_row_key` already reach it -- this file
    # keeps kalshi_catalogue imports local on purpose.
    from syndicate.features.shared.kalshi_catalogue import segment_for_board_row

    # WHICH SERIES A SEGMENT ROW ACTUALLY MET. Both are keyed by series so a
    # zero in one has the other as its denominator -- `segment_has_no_matching
    # _series: 0` was read three separate ways today precisely because it had
    # none.
    segment_matched_series: dict[str, int] = {}
    segment_refused_series: dict[str, int] = {}

    def _refuse(reason: str) -> None:
        reasons[reason] = reasons.get(reason, 0) + 1

    # LADDER RUNGS, COLLECTED AS THE MATCHES ARE BUILT -- the same place
    # `polymarket_board_join` collects them, and for the same reason: the check
    # has to run over what the join actually PRICED. Reading the board rows
    # instead would test a population no order can be placed from, and would
    # miss the case this exists for, which is two Kalshi contracts disagreeing
    # with each other after the half-point conversion.
    #
    # `(line, probability, index into `matches`)`. The index is what lets a
    # violation condemn the whole ladder without a second join.
    ladder_points: dict[
        tuple[str, str, str, str, str], list[tuple[float, float, int]]
    ] = {}
    # Rungs the check could not take, by reason. Named and reported rather than
    # dropped: a ladder count with no skip count cannot say whether "0 ladders
    # refused" means a clean book or an instrument that saw nothing.
    ladder_skips: dict[str, int] = {}

    def _note_rung(row: Mapping[str, Any], match: Mapping[str, Any]) -> None:
        market_name = _row_market(row)
        if market_name in _LADDER_AMBIGUOUS_MARKETS:
            ladder_skips["ambiguous_subject"] = (
                ladder_skips.get("ambiguous_subject", 0) + 1
            )
            return
        key = _ladder_key(row)
        if key is None:
            ladder_skips["unkeyable"] = ladder_skips.get("unkeyable", 0) + 1
            return
        try:
            line = float(match.get("line"))
            probability = float(match.get("kalshi_probability"))
        except (TypeError, ValueError):
            # A moneyline has no line, and a market can carry an American price
            # with no probability field. Neither is a defect and neither is a
            # rung; both are counted so the denominator stays readable.
            ladder_skips["no_line_or_probability"] = (
                ladder_skips.get("no_line_or_probability", 0) + 1
            )
            return
        if probability != probability or line != line:  # NaN
            ladder_skips["no_line_or_probability"] = (
                ladder_skips.get("no_line_or_probability", 0) + 1
            )
            return
        ladder_points.setdefault(key, []).append((line, probability, len(matches) - 1))

    wanted_date = str(selected_date or "").strip()[:10]

    # ----------------------------------------------------------------------
    # SOCCER DATES BY FIXTURE; THE BOARD DATES BY SLATE.
    # ----------------------------------------------------------------------
    #
    # `wanted_date` is ONE date -- the slate being committed, i.e. today -- and
    # every market whose ticker names another game date refuses
    # `market_is_for_another_date`. For a same-day sport that is exactly right.
    #
    # SOCCER IS NEVER SAME-DAY, so for soccer that check can only ever return
    # zero. MEASURED 2026-09-01T19:51:44Z from this join's own `BY_GAME_DATE`
    # and `TRIM_BY_SPORT` lines, on a build with `demand={'soccer': 1541}` and
    # `kept_by_sport={'soccer': 918}`:
    #
    #     soccer markets dated 2026-09-01 (today) ...........   0
    #     soccer markets dated 2026-09-02 .. 2026-09-15 ...... 918
    #       KXMLSTOTAL, KXMLSSPREAD, KXLALIGA{GAME,SPREAD,TOTAL},
    #       KXLIGUE1{...}, KXSERIEA{...}, KXBUNDESLIGA{...},
    #       KXEREDIVISIE{...}, KXBELGIANPLGAME, KXBUNDESLIGA2GAME
    #
    # 918 markets fetched, trimmed INTO the working set on soccer's own demand,
    # and then refused by a date test -- while `market_is_for_another_date` was
    # the largest refusal in the join at 3,495 of 6,000.
    #
    # THE TITLE PARSER IS NOT THE BLOCKER AND MUST NOT BE "FIXED" AGAIN.
    # `unreadable_title` is 18 of 6,000 and every sampled family is an NCAAF
    # season award. `_SOCCER_DRAW`/`_SOCCER_BTTS`/`_SOCCER_TOTAL` and the
    # `more than`/`less than` spread wording have all read production titles
    # since 2026-08-28.
    #
    # SOCCER ONLY, AND THAT GATE IS THE WHOLE SAFETY ARGUMENT -- copied
    # deliberately from `polymarket_board_join`, which fixed this same defect
    # for this same sport and states it: MLB plays the SAME FIXTURE on
    # consecutive days, so widening there could price tonight's game off
    # tomorrow's market, which is a worse bug than the one being fixed. Soccer
    # club pairs do not repeat inside the horizon.
    #
    # FORWARD ONLY. A market dated BEFORE the slate is a settled or in-progress
    # contract; matching one would price a live board row off a resolved market.
    #
    # NOTHING HERE RELAXES FIXTURE IDENTITY. The widened markets go through the
    # same `_resolve_event` club-blob match, and its `event_matches_two_games`
    # refusal is the backstop if a club pair ever does repeat in the window.
    #
    # THE HORIZON IS THE SIBLING JOIN'S, not a new number:
    # `polymarket_board_join._FORWARD_HORIZON_DAYS = 14`, and Kalshi's soccer
    # set occupies exactly that span (09-02..09-15 on the measured build).
    #
    # PER SPORT NOW, because the horizon is a property of the SPORT'S calendar
    # and not of this join. Soccer keeps 14; NCAAF gets a week. See
    # `_FORWARD_HORIZON_DAYS`.
    _forward_horizon_by_sport: dict[str, str] = {}
    if wanted_date:
        for _sport, _days in _FORWARD_HORIZON_DAYS.items():
            try:
                _forward_horizon_by_sport[_sport] = (
                    _dt.date.fromisoformat(wanted_date) + _dt.timedelta(days=_days)
                ).isoformat()
            except ValueError:
                _forward_horizon_by_sport = {}
                break
    _forward_sports = _forward_date_sports()

    # KALSHI'S OWN CLUB CODE -> NAME PAIRING, derived once per build from the
    # market list already in hand. See `build_club_code_names`: the venue
    # publishes "<Club> wins" beside the ticker whose suffix IS the code, so
    # this is read rather than guessed, and it is scoped per competition
    # because four measured codes mean different clubs in different leagues.
    club_code_names = build_club_code_names(kalshi_markets)
    club_code_collisions = build_club_code_collisions(kalshi_markets)
    # ...and each EVENT's own pairing, which settles a code the competition shares
    # between two clubs (KXUEL `LEV`, `CEL`). See `build_event_club_code_names`.
    club_code_event_names = build_event_club_code_names(kalshi_markets)
    # The game-line resolver's inputs, built ONCE: `board_rows` is fixed from here
    # on, so its distinct games are too, and every market of one game shares a
    # blob (see `_resolve_event`).
    resolve_games = _distinct_games(board_rows)
    resolve_memo: dict = {}

    # Bound ONCE here rather than per market: this file imports
    # `sport_for_series` function-locally everywhere else, and `_date_ok` runs
    # once per market over a 6,000-market working set.
    from syndicate.features.shared.kalshi_catalogue import (
        sport_for_series as _sport_for_series,
    )

    def _date_verdict(game_date: str, market: Mapping[str, Any]) -> str:
        """Does this market's game date serve the slate being committed?

        Returns `ok`, `forward_sport_off`, or `wrong_date` -- THREE outcomes,
        not two, and the middle one is the reason this stopped being a bool.

        Exact for every sport. A sport on the forward list additionally accepts
        a FUTURE fixture inside ITS horizon, because those sports' board rows
        carry the slate date while their markets carry the fixture date.

        `forward_sport_off` means: this market is inside the horizon its sport
        WOULD get, and its sport is not on the list. That is the population
        `SYNDICATE_KALSHI_FORWARD_DATE_SPORTS` governs, counted while the flag
        is still off -- so turning it on is a decision taken against a measured
        number instead of a guess. Rolled into `market_is_for_another_date` it
        was unmeasurable: that counter also holds last week's settled games and
        every futures contract, which is 4,237 of 6,000 on a quiet build.
        """
        if game_date == wanted_date:
            return "ok"
        sport = _sport_for_series(market.get("series"))
        horizon = _forward_horizon_by_sport.get(str(sport or ""))
        if not horizon or not (wanted_date < game_date <= horizon):
            # Stale, or beyond any horizon this sport could ever get. No flag
            # would admit it, so it is not the flag's population.
            return "wrong_date"
        if sport not in _forward_sports:
            return "forward_sport_off"
        return "ok"

    for market in kalshi_markets:
        # THE CATALOGUE DECIDES WHAT THIS MARKET IS, for every sport at once.
        # This used to be a two-entry series table plus a private title parser,
        # which is a mapping that works for two series and stops at three.
        verdict = _classify(market)
        if verdict.get("status") != "ok":
            reason = str(verdict.get("reason"))
            if reason == REASON_UNREADABLE_TITLE:
                # THE GRAMMAR WORK LIST, WRITTEN FROM DATA -- same argument as
                # the alias sample below, and now the LARGEST remaining refusal
                # on an MLB slate rather than a secondary one. `unreadable_title` names the problem
                # and then withholds the one thing needed to fix it: the title.
                # 216 markets a build refused with the string never printed.
                #
                # Guessing at Kalshi's wording is specifically what failed here
                # before: three grammars written against an imagined phrasing
                # matched NONE of production and 302 markets came back
                # unreadable on the first build (see the grammar block in
                # `kalshi_catalogue.py`). The titles are readable from the same
                # payload the join already holds, so there is no reason to
                # guess.
                #
                # ONE ROW PER SERIES. A series shares a title grammar, so a
                # second title from the same series teaches nothing while a
                # first title from a new series is a whole market family. That
                # is also what keeps `KXMLBGAME` -- the moneyline, and the
                # market the rejected live order wanted -- from being buried
                # under whichever series happens to be largest.
                series = str(market.get("series") or "").strip()
                # THE COMPLETE PER-SERIES COUNT, beside the bounded sample.
                #
                # The sample is one title per series capped at 10, which names
                # the GRAMMAR but cannot answer "is series X in here at all" --
                # and that is the question that matters when a specific market
                # family is missing. Measured 2026-08-25T16:56:46Z, the sample
                # returned 10 series and `KXMLBGAME` (the moneyline) was not
                # among them, which is not evidence either way while more than
                # 10 series refuse. A count is small, complete, and settles it.
                unreadable_by_series[series] = unreadable_by_series.get(series, 0) + 1
                # ONE SAMPLE PER SERIES, and the bound is on SERIES rather
                # than on samples. At `< 10` the cap was reached by the noisiest
                # families and every quieter series went unnamed: on 2026-08-25
                # `by_series` reported eight soccer series `unreadable_title`
                # (413 markets) while not one soccer TITLE appeared in the
                # sample, so the grammar gap could be counted and not read.
                # De-duplicated by series already, so this is 40 short strings
                # at worst -- the cost of the low cap was another cycle.
                if series not in unreadable_series and len(unreadable_titles) < MAX_UNREADABLE_SAMPLES:
                    unreadable_series.add(series)
                    unreadable_titles.append(
                        {
                            "series": series,
                            "title": str(market.get("title") or ""),
                            "ticker": str(market.get("ticker") or ""),
                        }
                    )
            _refuse(reason)
            continue

        # ANOTHER COMPETITION, REFUSED BEFORE EITHER PAIRING PATH. Game lines
        # resolve by event blob and props by player name; a women's or basketball
        # series reaches a men's soccer row through either, so the gate sits
        # above both. See `series_competition_verdict`.
        other_competition = series_competition_verdict(verdict.get("series"), verdict.get("sport"))
        if other_competition:
            _refuse(REASON_SERIES_COMPETITION)
            entry = competition_refused_by_series.setdefault(
                str(verdict.get("series") or ""), {"as": other_competition, "n": 0}
            )
            entry["n"] += 1
            continue

        if verdict.get("needs_event_identity"):
            # A player prop names a human, and a human plays one game a day, so
            # (player, market, line) is a complete identity. A total names
            # NEITHER team, so pairing it needs the game -- and the game is in
            # the ticker, which is where the game date turned out to be too:
            # `KXMLBHR-26AUG242140MINATH-...` is MIN at ATH.
            #
            # GATED OFF BY DEFAULT. The identity is resolved by matching
            # Kalshi's concatenated club codes against OUR schedule
            # (`match_event_blob`), and the flag decides only whether a resolved
            # game may be priced. The resolver runs and REPORTS on every build,
            # so the measurement arrives before the money does.
            #
            # THAT MEASUREMENT HAS NOW ARRIVED, and it retired the worry this
            # comment used to carry. It read: "how often our codes agree with
            # Kalshi's is UNMEASURED -- `OAK` against `ATH` is a real
            # possibility and every such gap is an alias nobody has written
            # yet." Measured across two consecutive builds, once the date was
            # checked before the resolver rather than after it:
            #
            #   16:14:40Z  matched=5  {'event_not_on_our_board': 20,
            #                          'market_is_for_another_date': 512, ...}
            #   16:41:09Z  matched=4  {'market_is_for_another_date': 532, ...}
            #
            # `event_not_on_our_board` went 20 -> 0 and the date counter took
            # exactly those 20. Every one was a stale game, not a club code we
            # could not read; there is no alias gap on this slate. The club map
            # is not the game-line blocker and adding spellings to it would
            # have changed nothing.
            #
            # A total joined to the wrong game is a confidently-priced bet on
            # strangers, so `ambiguous` and `no_match` are refused by name and
            # never softened into a best guess.
            # DATE FIRST, BEFORE THE CLUB CODES. This check used to sit
            # below the resolver, and being second made it unreachable for the
            # markets it describes: `_resolve_event` matches the blob against
            # TODAY'S board, so a game line from another date cannot resolve
            # and died as `event_not_on_our_board` -- a club code we failed to
            # recognise -- without the date ever being read.
            #
            # MEASURED 2026-08-25T16:14:40Z. All 8 sampled "unrecognised" MLB
            # events were `ATLMIL` on `26AUG23`, two days stale:
            #
            #   JOIN_EVENTS unmatched=[{'kalshi': 'ATLMIL',
            #       'ticker': 'KXMLBSPREAD-26AUG231910ATLMIL-MIL4', ...}, ...]
            #
            # `ATLMIL` is a blob the resolver handles fine. Nothing was wrong
            # with our club map; the game was simply over. That is exactly the
            # `#505` failure the counters above are named to prevent -- "Kalshi
            # has nothing we bet" and "our join is broken" sharing one number
            # -- reappearing one layer down, where the reason names were right
            # but their ORDER made one impersonate the other.
            #
            # The date is in the ticker (`game_date_from_ticker`), so it is
            # answerable without the board. Asking it first keeps
            # `event_not_on_our_board` a true alias-gap count and keeps the
            # JOIN_EVENTS sample an alias work list rather than a list of
            # yesterday's games.
            if wanted_date:
                game_date = game_date_from_ticker(market.get("ticker"))
                if game_date is None:
                    _refuse(REASON_UNDATABLE)
                    continue
                _verdict = _date_verdict(game_date, market)
                if _verdict != "ok":
                    _refuse(
                        REASON_FORWARD_DATE_SPORT_OFF
                        if _verdict == "forward_sport_off"
                        else REASON_WRONG_DATE
                    )
                    continue

            resolution = _resolve_event(
                market,
                board_rows,
                club_code_names,
                games=resolve_games,
                memo=resolve_memo,
                collided=club_code_collisions,
                event_names=club_code_event_names,
            )
            _count_sport_scope(market, resolution)
            status = str(resolution.get("status") or "")
            if resolution.get("matched_by") == "commence_time":
                # A doubleheader half that was separated on start time. Counted
                # here rather than inferred from `matched`, because `matched`
                # moves for a dozen unrelated reasons every slate.
                doubleheader_resolved += 1
            if status == "no_match":
                # THE ALIAS LIST, WRITTEN FROM DATA. `event_not_on_our_board`
                # is a count; it cannot say WHICH code we failed to recognise,
                # and guessing at club spellings is how a bet lands on the
                # wrong game. This prints Kalshi's blob beside the blobs our
                # own board offered for the same date, so the missing alias is
                # readable rather than inferred. Bounded at 8 -- enough to name
                # the pattern, not enough to flood the log money moves through.
                #
                # ONE ROW PER BLOB, and the budget is spent on DISTINCT codes.
                # The bound used to be `len(unmatched_samples) < 8`, which
                # takes the first eight markets rather than the first eight
                # codes -- and one game offers far more than eight. Measured
                # 2026-08-25T16:14:40Z, all 8 slots went to `ATLMIL`: six
                # spreads and two team totals off a single event, so a sample
                # built to enumerate missing aliases named exactly one thing
                # and said nothing about the other 19 refusals. A blob is what
                # an alias is written against, so a blob is the unit to
                # deduplicate on.
                blob = str(resolution.get("blob") or "")
                if blob not in unmatched_blobs and len(unmatched_samples) < 8:
                    unmatched_blobs.add(blob)
                    unmatched_samples.append(
                        {
                            "kalshi": resolution.get("blob"),
                            "ticker": market.get("ticker"),
                            "sport": resolution.get("sport"),
                        }
                    )
            if status != "ok":
                _refuse(
                    REASON_EVENT_AMBIGUOUS
                    if status == "ambiguous"
                    else REASON_EVENT_UNMATCHED
                )
                continue
            if not game_lines_enabled():
                # RESOLVED, and still not priced. Counted separately from the
                # unresolved ones so the log answers "would this work?" while
                # the answer is still free.
                _refuse(REASON_GAME_LINES_DISABLED)
                continue

            # THE PRICING PATH. Until now this fell through to
            # `needs_event_mapping` even when the event HAD resolved, so 60
            # game lines a build were identified and then dropped -- the flag
            # bought measurement and nothing else.
            # WHICH BOARD LINE DOES THIS KALSHI MARKET NAME?
            #
            # A TEAM SPREAD STATES A MARGIN, NOT A HANDICAP, AND THE TWO CARRY
            # OPPOSITE SIGNS. "Texas wins by over 1.5 runs" is the board's
            # `TEX -1.5`; the board writes that same game's other row as
            # `CWS +1.5`. Keying this lookup on Kalshi's bare magnitude paired
            # the market with `TEX +1.5` -- THE ROW FOR THE OPPOSITE BET --
            # purely because 1.5 == 1.5.
            #
            # MEASURED 2026-08-26 against the live book: all 11 spread orders
            # carrying a ticker named THE TEAM THEY WERE FADING (TEX +1.5 ->
            # ...-TEX2, KC +1.5 -> ...-KC2), while every -1.5 row -- the one
            # that genuinely corresponds to a "wins by over" market -- was
            # stamped with no ticker at all. Nothing reached the venue only
            # because `_side_to_kalshi` refuses `home`/`away` on spreads; that
            # refusal was the last guard, not a gap to close.
            #
            # So both reachable rows are named explicitly, with the club each
            # one must wear:
            #     the NAMED club at -X  -> YES pays when it covers
            #     the OTHER club at +X  -> NO pays when it does not
            event_id = str(resolution.get("event_id") or "")
            market_key = verdict["market"]
            is_team_spread = (
                verdict.get("grammar") == GRAMMAR_TEAM_SPREAD
                and verdict.get("line") is not None
                # A team TOTAL is club-named too, but its line is points, not a margin: no sign flip.
                and not (market_key in _LADDER_AMBIGUOUS_MARKETS and _team_totals_on())
            )
            if is_team_spread:
                strike = float(verdict["line"])
                wanted: tuple[tuple[Any, Any], ...] = ((-strike, True), (strike, False))
            elif verdict.get("line") is None:
                # A MONEYLINE (h2h, draw, btts) HAS NO LINE, AND THE INDEX KEYS IT
                # AT 0.0. `_parse_title` returns `line: None` and `_event_key`
                # indexes h2h rows at 0.0, so looking up `None` missed EVERY
                # moneyline. Measured 2026-10-15 on the fleet: 528 moneyline
                # markets, 0 h2h matches, while the fan-in showed Kalshi as the
                # best h2h price. The commit's resolvers come from these matches,
                # so those rows were refused or priced with no ticker.
                wanted = ((0.0, None),)
            else:
                wanted = ((verdict["line"], None),)
            is_line_less = verdict.get("line") is None

            game_rows: list[tuple[Mapping[str, Any], Any, Any]] = []
            for board_line, expect_named in wanted:
                for candidate in by_event.get((event_id, market_key, board_line)) or ():
                    game_rows.append((candidate, board_line, expect_named))
            if not game_rows:
                _refuse(REASON_NO_BOARD_ROW)
                continue

            yes_price = _as_float(market.get("yes_american"))
            no_price = _as_float(market.get("no_american"))
            if yes_price is None and no_price is None:
                _refuse(REASON_NO_PRICE)
                continue

            # WHICH SIDE IS KALSHI'S `YES`? Two different questions depending
            # on the grammar, and getting it wrong is a real bet on the
            # opposite outcome at a confident price.
            subject = verdict.get("subject")
            for row, board_line, expect_named in game_rows:
                board_side = str(row.get("side") or "").strip().lower()
                if market_key == "btts" and subject == "btts":
                    # A true two-way contract: YES is the board's `btts|yes`.
                    if board_side not in {"yes", "no"}:
                        _refuse("unmapped_board_side")
                        continue
                    kalshi_side = board_side
                elif market_key in _MONEYLINE_KEYS and subject == "draw":
                    # "Tie is the result": YES is the draw row. NO is "either
                    # club wins", which no single board row is.
                    if board_side != "draw":
                        _refuse(REASON_THREE_WAY_NO_LEG)
                        continue
                    kalshi_side = "yes"
                elif subject and market_key in _MONEYLINE_KEYS and board_side == "draw":
                    # "<Club> wins" never prices the draw row, YES or NO.
                    _refuse(REASON_THREE_WAY_NO_LEG)
                    continue
                elif subject and market_key in _LADDER_AMBIGUOUS_MARKETS and _team_totals_on():
                    # ONE CLUB'S POINTS (`SYNDICATE_KALSHI_TEAM_TOTALS`, absent = off). Both clubs' rows share
                    # (event, team_totals, line), so the row's own `team` must name the SAME club as the title,
                    # resolved against this game's two clubs; the other club's row is skipped, never priced.
                    _tt_sport = verdict.get("sport") or resolution.get("sport")
                    named = _side_for_team(subject, resolution, sport=_tt_sport)
                    row_club = _side_for_team(row.get("team"), resolution, sport=_tt_sport)
                    if named is None or row_club is None:
                        _refuse(REASON_TEAM_SIDE_UNRESOLVED)
                        continue
                    if row_club != named:
                        continue
                    if board_side in {"over", "o"}:
                        kalshi_side = "yes" if verdict.get("side") == "over" else "no"
                    elif board_side in {"under", "u"}:
                        kalshi_side = "no" if verdict.get("side") == "over" else "yes"
                    else:
                        _refuse("unmapped_board_side")
                        continue
                elif subject:
                    # A TEAM-NAMED market: "Texas wins by over 3.5 runs" is YES
                    # on Texas. The board row's side is `away`/`home`, so the
                    # named club has to be resolved against the event's own two
                    # clubs -- never positionally, and never by assuming the
                    # first team named is the away side.
                    named = _side_for_team(
                        subject,
                        resolution,
                        sport=verdict.get("sport") or resolution.get("sport"),
                    )
                    if named is None:
                        # We cannot say which club this names. REFUSED: a coin
                        # flip between two sides of a real game is a bet on the
                        # wrong team half the time.
                        _refuse(REASON_TEAM_SIDE_UNRESOLVED)
                        continue
                    if board_side not in {"away", "home"}:
                        _refuse("unmapped_board_side")
                        continue
                    # YES pays when the NAMED club covers. So the board row for
                    # that club takes the yes quote, and the other side takes no.
                    is_named = board_side == named
                    if expect_named is not None and is_named is not expect_named:
                        # The right line wearing the wrong club: this market's
                        # margin belongs to the other team, so our board never
                        # wrote a row for it. REFUSED BY NAME -- pricing it here
                        # is precisely the inversion this block exists to stop.
                        _refuse(REASON_SPREAD_ORIENTATION)
                        continue
                    if market_key in _MONEYLINE_KEYS and not is_named:
                        # EACH CLUB'S MONEYLINE ROW TAKES ITS OWN CONTRACT, AND
                        # ONLY ON YES. Kalshi lists one market per club (`-MIN`,
                        # `-ATH`), and `kalshi_orders._side_to_kalshi` buys YES on
                        # whatever ticker an h2h home/away row carries. Stamping
                        # the ATH row with `-MIN` on the NO leg (the spread
                        # pattern) would have bought YES on Minnesota for an
                        # Athletics bet whenever `-MIN` was the last match on the
                        # key. It is also wrong on its own terms in a three-way:
                        # NO on "<Club> wins" pays on the draw too.
                        _refuse(REASON_ML_OTHER_CLUB)
                        continue
                    kalshi_side = "yes" if is_named else "no"
                else:
                    # A TOTAL names no club, so the side is the direction the
                    # title already gave us.
                    if board_side in {"over", "o"}:
                        kalshi_side = "yes" if verdict.get("side") == "over" else "no"
                    elif board_side in {"under", "u"}:
                        kalshi_side = "no" if verdict.get("side") == "over" else "yes"
                    else:
                        _refuse("unmapped_board_side")
                        continue

                kalshi_price = yes_price if kalshi_side == "yes" else no_price
                if kalshi_price is None:
                    _refuse(REASON_NO_PRICE)
                    continue
                # SEGMENT AGREEMENT, COUNTED. `_match_key`/`_row_key` already
                # refuse this pairing downstream -- but SILENTLY, by two keys
                # failing to compare equal, which is indistinguishable from a
                # venue that stopped quoting. Two consequences fixed here:
                #
                #  1. `REASON_SEGMENT_MISMATCH` was defined and referenced
                #     NOWHERE. A named refusal that can never fire is not an
                #     instrument, and `#601`'s own stated verification asked for
                #     a count that did not exist.
                #  2. Without this, a full-game `KXMLBTOTAL` still COLLECTS the
                #     `first3` board row -- `_board_key`/`_event_key` are
                #     3-tuples with no segment -- and builds a match record the
                #     resolver can never price. `matched` counted a phantom.
                if not _segments_agree(row, verdict):
                    _seg_key = "%s->%s" % (
                        segment_for_board_row(row) or "?", verdict.get("series") or "?")
                    segment_refused_series[_seg_key] = (
                        segment_refused_series.get(_seg_key, 0) + 1)
                    _refuse(REASON_SEGMENT_MISMATCH)
                    continue
                _seg = segment_for_board_row(row)
                if _seg and _seg != "full":
                    _k = "%s->%s" % (_seg, verdict.get("series") or "?")
                    segment_matched_series[_k] = segment_matched_series.get(_k, 0) + 1
                matches.append(
                    {
                        "ticker": market.get("ticker"),
                        "series": verdict.get("series"),
                        "market": verdict["market"],
                        "player_name": None,
                        "team": subject,
                        "board_team": row.get("team"),
                        # THE BOARD'S SIGNED LINE, not Kalshi's magnitude.
                        # `_match_key` and `_row_key` must name the same bet;
                        # storing the strike here would rebuild the +X/-X
                        # collision inside the ticker resolver's index.
                        # A line-less market keeps NO line (None), because that is
                        # what `_row_key` reads off an h2h row. 0.0 is only the
                        # index's slot; stored here it would never resolve.
                        "line": None if is_line_less else board_line,
                        "board_side": board_side,
                        "kalshi_side": kalshi_side,
                        "kalshi_american": kalshi_price,
                        "kalshi_probability": market.get(
                            "yes_probability" if kalshi_side == "yes" else "no_probability"
                        ),
                        "board_price": row.get("quote", {}).get("price")
                        if isinstance(row.get("quote"), Mapping)
                        else None,
                        "board_event_id": row.get("event_id"),
                        "model_edge_pct": row.get("model_edge_pct"),
                        "game_line": True,
                    }
                )
                _note_rung(row, matches[-1])
            continue

        series = verdict.get("series")
        board_market = verdict["market"]
        line = verdict["line"]
        player_key = normalize_person(verdict.get("subject"))
        parsed = {"player_name": verdict.get("subject"), "player_key": player_key}
        rows = by_key.get((board_market, player_key, line))

        # THE DATE CHECK RUNS AFTER THE KEY LOOKUP, not before it. Ordering it
        # first is cheaper and it is what this module shipped with -- and it
        # cost a whole diagnostic cycle: `market_closes_on_another_date: 213`
        # swallowed every market before anything could report whether the NAMES
        # agreed, so one wrong assumption hid another. Refusing late means one
        # run answers both questions: `would_match_but_wrong_date` says the key
        # is right and only the calendar disagrees, while `no_matching_board_row`
        # says the key is still wrong.
        if wanted_date:
            # THE GAME DATE COMES FROM THE TICKER, NOT FROM `close_time`.
            # `close_time` is a SETTLEMENT deadline days after the event --
            # `KXMLBHR-26AUG242140MINATH-...` closes 2026-08-28 for a game on
            # the 24th -- so comparing it to the board's slate date refused
            # every market on every build: `matched=0 reasons={
            # 'market_closes_on_another_date': 190}` for hours, straight
            # through a live slate. The DATE_FIELDS probe was printing the
            # disproof the whole time; nothing had read it.
            game_date = game_date_from_ticker(market.get("ticker"))
            if game_date is None:
                # NO FALLBACK TO `close_time`. Falling back would reinstate the
                # bug this replaces, and it would do it silently on exactly the
                # markets whose identity we understand least. An undatable
                # market gets its own reason so the count is visible.
                _refuse(REASON_UNDATABLE)
                continue
            _verdict = _date_verdict(game_date, market)
            if _verdict != "ok":
                if _verdict == "forward_sport_off":
                    # Same split as the game-line branch above. Kept ahead of
                    # `would_match_but_wrong_date` because it is the STRONGER
                    # statement: the calendar is not the disagreement, the flag
                    # is, and that distinction is the flag's whole instrument.
                    _refuse(REASON_FORWARD_DATE_SPORT_OFF)
                else:
                    _refuse(
                        REASON_WOULD_MATCH_WRONG_DATE if rows else REASON_WRONG_DATE
                    )
                continue

        if not rows:
            _refuse(REASON_NO_BOARD_ROW)
            continue

        # WHICH GAME THIS CONTRACT SETTLES ON. Measured 2026-09-22, TB @ NYY
        # doubleheader: `KXMLBTB-26SEP221305TBNYYG1-TBJARANDA8-2` keyed onto
        # Jonathan Aranda's TB 1.5 rows from BOTH halves, and so did game 2's
        # contract; the resolver below keeps the LAST match per row, so one
        # half always carried the other game's ticker -- the ticker the order
        # path submits. The game-line branch has resolved the event since
        # 2026-09-04; props never asked. Asked here only when it can matter --
        # rows from more than one game, or a ticker carrying a doubleheader
        # suffix -- so an ordinary prop never gains a new way to be refused
        # (its club codes are never consulted today).
        from syndicate.features.shared.kalshi_catalogue import (
            _split_doubleheader,
            event_blob_from_ticker,
        )

        row_events = {str(r.get("event_id") or "") for r in rows}
        _dh_number = _split_doubleheader(event_blob_from_ticker(market.get("ticker")) or "")[1]
        if len(row_events) > 1 or _dh_number is not None:
            resolution = _resolve_event(
                market, rows, club_code_names, collided=club_code_collisions,
                event_names=club_code_event_names,
            )
            _count_sport_scope(market, resolution)
            wanted_event = str(resolution.get("event_id") or "")
            if str(resolution.get("status") or "") != "ok" or not wanted_event:
                _refuse(REASON_PROP_GAME_UNRESOLVED)
                continue
            rows = [r for r in rows if str(r.get("event_id") or "") == wanted_event]
            if not rows:
                _refuse(REASON_PROP_GAME_UNRESOLVED)
                continue
            prop_game_resolved += 1

        yes_price = _as_float(market.get("yes_american"))
        no_price = _as_float(market.get("no_american"))
        if yes_price is None and no_price is None:
            _refuse(REASON_NO_PRICE)
            continue

        for row in rows:
            side = str(row.get("side") or "").strip().lower()
            # EACH SIDE FROM ITS OWN QUOTE. See the module docstring -- deriving
            # one from the other erases the spread and invents edge.
            if side in {"over", "o"}:
                kalshi_price = yes_price
                kalshi_side = "yes"
            elif side in {"under", "u"}:
                kalshi_price = no_price
                kalshi_side = "no"
            elif side in {"yes", "no"} and board_market in _doubles_markets_on():
                # A Yes/No prop names its own leg: the board's Yes is Kalshi's YES, its No is NO.
                kalshi_price = yes_price if side == "yes" else no_price
                kalshi_side = side
            else:
                _refuse("unmapped_board_side")
                continue
            if kalshi_price is None:
                _refuse(REASON_NO_PRICE)
                continue
            # See the game-line branch. Props are whole-game today, so this
            # is expected to read zero -- which is the point: a guard that only
            # ever fires is a guard nobody can calibrate, and one that never
            # fires here proves the prop book is not being reclassified.
            if not _segments_agree(row, verdict):
                _seg_key = "%s->%s" % (
                    segment_for_board_row(row) or "?", verdict.get("series") or "?")
                segment_refused_series[_seg_key] = (
                    segment_refused_series.get(_seg_key, 0) + 1)
                _refuse(REASON_SEGMENT_MISMATCH)
                continue
            _seg = segment_for_board_row(row)
            if _seg and _seg != "full":
                _k = "%s->%s" % (_seg, series or "?")
                segment_matched_series[_k] = segment_matched_series.get(_k, 0) + 1
            matches.append(
                {
                    "ticker": market.get("ticker"),
                    "series": series,
                    "market": board_market,
                    "player_name": parsed["player_name"],
                    "line": line,
                    "board_side": side,
                    "kalshi_side": kalshi_side,
                    "kalshi_american": kalshi_price,
                    "kalshi_probability": market.get(
                        "yes_probability" if kalshi_side == "yes" else "no_probability"
                    ),
                    "board_price": row.get("quote", {}).get("price")
                    if isinstance(row.get("quote"), Mapping)
                    else None,
                    "board_event_id": row.get("event_id"),
                    "model_edge_pct": row.get("model_edge_pct"),
                }
            )
            _note_rung(row, matches[-1])

    # ----------------------------------------------------------------------
    # THE LADDER GATE. See `REASON_LADDER_NOT_MONOTONIC` for the invariant and
    # `_LADDER_SIDE_DIRECTION` for the direction rule.
    # ----------------------------------------------------------------------
    #
    # TRUNCATION IS NOT INCOHERENCE, and this is the distinction the whole
    # block is built around. `pipeline/kalshi_odds_refresh.py` logs a
    # `KXNCAAFSPREAD` ladder arriving as 400 rungs of 1,994 -- a real, logged
    # defect -- and a ladder that is a CONTIGUOUS SUBSET of the venue's book is
    # still internally consistent. So the check compares only the rungs it
    # HAS, pairwise in line order, and never reasons about a gap: a missing
    # 2.5 between a 1.5 and a 3.5 changes nothing, because the invariant holds
    # between any two rungs regardless of what sits between them. There is
    # deliberately no "expected rung count" anywhere in here.
    ladder_mode = kalshi_ladder_monotonic_mode()
    ladders_checked = 0
    ladders_monotonic = 0
    ladders_single_rung = 0
    ladders_duplicate_line = 0
    ladder_violations: dict[str, int] = {}
    ladder_worst_points: dict[str, float] = {}
    ladder_samples: list[dict[str, Any]] = []
    drop_indices: set[int] = set()
    worst_points_overall = 0.0
    if ladder_mode != "off":
        for (event_id, market_name, player, side_name, segment), points in (
            ladder_points.items()
        ):
            lines = {round(line, 6) for line, _p, _i in points}
            if len(lines) < 2:
                # One rung is a price, not a ladder. Counted, because "0
                # violations" over a book that is ALL single rungs is a very
                # different reading from "0 violations" over 300 real ladders.
                ladders_single_rung += 1
                continue
            if len(lines) != len(points):
                # Two contracts priced the SAME board row -- a venue
                # disagreement, not an ordering error, and choosing between
                # them to build the sequence would be a guess. Skipped by name.
                ladders_duplicate_line += 1
                continue
            ladders_checked += 1
            direction = _LADDER_SIDE_DIRECTION[side_name]
            ordered = sorted(points, key=lambda t: t[0])
            worst = 0.0
            worst_pair: tuple[float, float] | None = None
            for (l_a, p_a, _ia), (l_b, p_b, _ib) in zip(ordered, ordered[1:]):
                # `direction < 0` (over): p must not RISE, so a rise is the
                # violation. `direction > 0` (under, and every spread side):
                # p must not FALL, so a fall is the violation.
                delta = (p_b - p_a) if direction < 0 else (p_a - p_b)
                if delta > worst:
                    worst = delta
                    worst_pair = (l_a, l_b)
            # The counter key aggregates per MARKET FAMILY -- the ladder key
            # carries the player token and the event, and counting on those
            # would turn this summary into a roster of every prop on the slate.
            counter_key = f"{market_name}|{side_name}"
            if worst > LADDER_TOLERANCE:
                ladder_violations[counter_key] = ladder_violations.get(counter_key, 0) + 1
                points_worst = round(worst * 100.0, 2)
                worst_points_overall = max(worst_points_overall, points_worst)
                ladder_worst_points[counter_key] = max(
                    ladder_worst_points.get(counter_key, 0.0), points_worst
                )
                drop_indices.update(i for _l, _p, i in points)
                if len(ladder_samples) < 6:
                    ladder_samples.append(
                        {
                            "event_id": event_id[:16],
                            "market": market_name,
                            "player": player or None,
                            "side": side_name,
                            "segment": segment,
                            # PROBABILITY POINTS, not a fraction. A magnitude
                            # quoted in two units across two venues is a
                            # magnitude nobody can compare.
                            "worst_points": round(worst * 100.0, 2),
                            "worst_between_lines": worst_pair,
                            "ladder": [(l, round(p, 4)) for l, p, _i in ordered][:8],
                        }
                    )
            else:
                ladders_monotonic += 1

    # REPORT-ONLY REFUSES NOTHING. `drop_indices` is computed either way -- the
    # count is the whole point of the report mode -- but only `enforce` acts on
    # it, so with the flag absent `matches` is byte-identical to a build
    # without this block and `reasons` gains no key.
    ladders_refused = 0
    matches_refused = 0
    if ladder_mode == "enforce" and drop_indices:
        ladders_refused = sum(ladder_violations.values())
        matches_refused = len(drop_indices)
        for _ in range(matches_refused):
            _refuse(REASON_LADDER_NOT_MONOTONIC)
        matches = [m for i, m in enumerate(matches) if i not in drop_indices]

    ladder_monotonic_report: dict[str, Any] = {
        "mode": ladder_mode,
        "rungs_seen": sum(len(v) for v in ladder_points.values()),
        "ladders_seen": len(ladder_points),
        "ladders_checked": ladders_checked,
        "ladders_single_rung": ladders_single_rung,
        "ladders_duplicate_line": ladders_duplicate_line,
        "ladders_monotonic": ladders_monotonic,
        "ladders_violating": sum(ladder_violations.values()),
        # What the gate ACTUALLY DID, which in `report` mode is nothing. Held
        # apart from `ladders_violating` so the two can never be read as one:
        # "we found 12" and "we dropped 12" are the same number only once the
        # flag is on.
        "ladders_refused": ladders_refused,
        "matches_refused": matches_refused,
        "worst_violation_points": worst_points_overall,
        "violations_by_market": dict(
            sorted(ladder_violations.items(), key=lambda kv: -kv[1])
        ),
        "worst_points_by_market": dict(
            sorted(ladder_worst_points.items(), key=lambda kv: -kv[1])
        ),
        "rungs_skipped": dict(sorted(ladder_skips.items())),
        "samples": ladder_samples,
    }

    # SAMPLES FROM BOTH SIDES, so a zero-match join says WHICH FIELD disagrees.
    # `no_matching_board_row: 132` alone is exactly the `#505` report -- a count
    # of failures with no way to see the mismatch. Keys from each side side by
    # side is what turns that into a fixable observation.
    kalshi_keys: list[str] = []
    for market in kalshi_markets:
        verdict = _classify(market)
        if verdict.get("status") != "ok":
            continue
        # Built by the SAME code path the join uses, so the sample cannot say
        # one thing while the join does another -- which would make this line
        # actively misleading rather than merely unhelpful.
        kalshi_keys.append(
            f"{verdict['market']}|{normalize_person(verdict.get('subject'))}|{verdict['line']}"
        )
        if len(kalshi_keys) >= 6:
            break
    board_keys = [f"{k[0]}|{k[1]}|{k[2]}" for k in list(by_key)[:5]]
    # The board's market vocabulary, counted -- if the market the catalogue
    # resolved is not in it, the mapping is simply wrong and that is visible at
    # a glance.
    board_markets: dict[str, int] = {}
    for row in board_rows:
        name = str(row.get("market") or "").strip().lower()
        if name:
            board_markets[name] = board_markets.get(name, 0) + 1

    sport_scope_report = {
        "mode": sport_scope_mode,
        "would_change": sum(sport_scope_by_kind.values()),
        "by_kind": dict(sorted(sport_scope_by_kind.items())),
        "samples": sport_scope_samples,
    }
    # ONE LINE PER BUILD, printed by the join itself: its callers each print
    # their own summary, and this count must not depend on which caller ran.
    print(
        f"[kalshi_board_join] SPORT_SCOPE mode={sport_scope_mode}"
        f" would_change={sport_scope_report['would_change']}"
        f" by_kind={sport_scope_report['by_kind']}"
        + (f" samples={sport_scope_samples}" if sport_scope_samples else ""),
        flush=True,
    )

    return {
        "kalshi_markets": len(kalshi_markets),
        "board_rows": len(board_rows),
        "matched": len(matches),
        # `<board segment>-><series>`, so "which contract priced this row" is a
        # READING. Reported even when empty: an absent key and a zero count are
        # the same silence that made this unanswerable in the first place.
        "segment_matched_series": dict(sorted(segment_matched_series.items())),
        "segment_refused_series": dict(sorted(segment_refused_series.items())),
        "reasons": dict(sorted(reasons.items())),
        # See `doubleheader_resolved` above: this is the field that verifies the
        # commence-time split, and it is reported even when zero so that "no
        # doubleheader today" and "the fix did nothing" stay distinguishable.
        "doubleheader_resolved": doubleheader_resolved,
        # Prop contracts pinned to their own game on a doubleheader (or across
        # a multi-date board). Zero on a day with no such pair; absence of the
        # FIELD means the code is not deployed.
        "prop_game_resolved": prop_game_resolved,
        # How many board rows described a bet another row already described --
        # main line and alternate line for the same event/line/side/segment.
        # Reported even when zero, for the same reason `doubleheader_resolved`
        # is: it is the rate that says whether the price tie-break in
        # `_collapse_duplicate_bets` is deciding anything, and a tie-break
        # nobody can see the frequency of is one nobody will revisit. Measured
        # 1 of 78 collapsed keys on a 553-row MLB slate.
        "alt_main_collisions": alt_main_collisions,
        # THE LADDER GATE'S OWN COUNTS. Reported in every mode, `off` included,
        # so the mode itself is a reading rather than a belief -- "the gate is
        # in report-only" is exactly the kind of claim `learnings.md` says must
        # be checked, not assumed.
        "ladder_monotonic": ladder_monotonic_report,
        # THE SPORT SCOPE'S COUNTS, in every mode (see `kalshi_join_sport_scope_mode`).
        "sport_scope": sport_scope_report,
        "kalshi_key_sample": kalshi_keys,
        # One refused title per series: what grammar is missing, not how many.
        "unreadable_titles": unreadable_titles,
        # ...and how many per series, complete, so a family that is ABSENT can
        # be distinguished from one the bounded sample simply did not reach.
        "unreadable_by_series": dict(
            sorted(unreadable_by_series.items(), key=lambda kv: -kv[1])
        ),
        "competition_refused_by_series": competition_refused_by_series,
        "board_key_sample": board_keys,
        "board_market_vocabulary": dict(
            sorted(board_markets.items(), key=lambda kv: -kv[1])[:12]
        ),
        # Kalshi blobs we could not pair, beside the blobs OUR board offered.
        # The count alone cannot say which club spelling is missing, and a club
        # alias guessed rather than read is how a bet reaches the wrong game.
        "unmatched_events": unmatched_samples,
        "board_event_sample": sorted(
            {
                f"{str(r.get('away_team') or '?')}{str(r.get('home_team') or '?')}"
                for r in board_rows
                if r.get("away_team") or r.get("home_team")
            }
        )[:12],
        "matches": matches,
    }
