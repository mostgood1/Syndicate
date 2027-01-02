# College basketball leads: rules written before any result (2027-01-02)

Data: men's 2025-26 corpus (6,275 games, ESPN BET closing totals). Choose on games dated before 2026-02-01, judge on games dated 2026-02-01 or later. Regular season only. Hit = actual total below (under) or above (over) the closing total, pushes dropped. Break-even at -110 is 52.4%. Four tries in total; no variants.

- I1 Conference familiarity: conference_game true -> bet UNDER the closing total.
- I2 Short benches: per team, share of minutes played by its five most-used players, averaged over its prior 8 games (needs 8). Game score = mean of both teams. Top third in the choose window (cut fixed there) -> UNDER.
- I3 Turnover mismatch: per team, turnovers per possession over its prior 8 games, both teams averaged. Top third in the choose window -> OVER.
- I4 Second meeting: a conference game where the same two teams already met earlier in the season -> UNDER.

A rule goes forward only if it clears 52.4% in both windows and its judge-window interval excludes 50%.
