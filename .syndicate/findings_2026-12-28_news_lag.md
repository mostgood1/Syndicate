# Does the DraftKings line lag NFL injury news? Test 1 (pregame), run as pre-registered

Rules: `.syndicate/prereg_2026-12-28_news_lag.md` (pushed before any result). Script: `scripts/ask_news_lag_test.py`.
Data: DK prop quotes from book_quotes for game days 2026-10-17..12-27; ESPN injury news since 10-13.

Result (pre-registered cut, nothing tuned):
- 140 qualifying news events (Out 124, Doubtful 16) in 96 games; 26-player events with usable lines in 27 games.
- 496 affected prop-lines (teammates' overs), 779 control lines (other team, same game).
- CLV (close minus price at news+60s): affected +0.17 pts, control +0.10, difference +0.07 pts, 95% [-0.13, +0.25].
- Hit rate 53.0% vs 50.0% implied (+3.0 pts, 95% [-5.5, +11.6]).
- Return at the over price at news: +0.3% (95% [-15.5, +16.5]); control -2.9%.

Verdict under the registered rules: NOT ENOUGH DATA. The rules need >=150 prop-lines from >=40 news events. Lines: 496 (met). Events with usable lines: 26 (not met; 140 qualified but most had no teammate DK quote at news time). The script's "sample size met" printout checked lines only and is wrong on this point.
Read on its own, the estimate is also far from the bar: the top of the CLV-difference interval is +0.25 pts against the +1.0 needed, so more events would very likely not change the answer. No sign DK lags ESPN news by the time we first see the quote (news captured every 5 min, so sub-5-min lag is untestable). Exploratory splits (not part of the verdict): Receiving Yards +0.03 pts, Receptions +0.63 pts, tiny n elsewhere.
Not answered: in-game news (needs the 30 s recorder) and sub-5-minute lags.
