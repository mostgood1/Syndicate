# Opponent score and the answering team's passing (claim from Amyn, 2026-12-25)

Claim: "the Bears are driving, that helps a Packers catches ticket" (a Bears score makes Green Bay throw).

Data: nflverse play-by-play, regular seasons 2018-2026, 32,173 opponent drive endings (TD, FG or punt) with at least 7 minutes left, 2,352 games. Script: `scripts/study_opponent_score_pass_rate.py`. For each ending, the answering team's pass rate (dropbacks over dropbacks plus runs), pass attempts per remaining minute and completion rate for the REST of the game.

| Opponent drive ended in | Answering team's pass rate, rest of game | Attempts per remaining minute | Completion rate | n |
|---|---|---|---|---|
| Touchdown | 61.5% | 0.747 | 58.8% | 9,724 |
| Field goal | 59.6% | 0.733 | 59.0% | 6,501 |
| Punt | 55.9% | 0.674 | 58.8% | 15,948 |

Same margin before the drive, same quarter and time left (regression): a touchdown adds **5.3 points** of pass rate (se 0.2) against a punt, a field goal **2.6 points**. Over the next 20 minutes of game time that is **+1.2 attempts** after a touchdown and **+0.6** after a field goal. **Completion rate does not move** (+0.1 / +0.4 points, se 0.2).

**The effect is the margin, not the touchdown itself.** Grouped by the margin AFTER the score, the pass rate is the same whatever ended the drive (behind 1-8: 62.1% after a TD, 61.4% after a FG, 62.5% after a punt; ahead 9+: 39.0 / 42.6 / 41.1). A Bears touchdown helps Green Bay's catches because it takes a lead away (ahead 1-8: about 52% passing; behind 1-8: about 62%; behind 9+: about 70%), not because a touchdown is special. By quarter at the same margin before: Q4 shows the biggest swing (ahead 9+: 26% after a punt, 38% after a touchdown; behind 1-8: 69% against 77%).

What it does not say: the cost of the time a long drive burns (fewer snaps left) is not separated here; it is in the per-minute figures only in part. Receivers' catches follow from attempts and a completion rate that does not move; the split of attempts among receivers is not measured here.
