# Why does NFL 24+ Q4 under differ by season? (explanation only, no new test, 2027-01-01)
From data already bought. Script: scripts/state_gap_hunt/explain_24plus.py. Q3-end total stands in for the trigger (the trigger is the first Q4 play).
| Season | 24+ games | median books | median delay | line | final | points the line left after Q3 | actual Q4 points | line minus actual | under wins | return |
| 2021 | 17 | 10 | 208 s | 48.3 | 47.1 | 11.7 | 10.5 | +1.2 | 0.53 | -1% |
| 2022 | 17 | 11 | 250 s | 47.4 | 44.1 | 11.1 | 7.8 | +3.3 | 0.76 | +49% |
| 2023 | 23 | 9 | 255 s | 51.2 | 50.2 | 11.8 | 10.8 | +0.9 | 0.70 | +40% |
| 2024 | 22 | 6 | 247 s | 50.0 | 49.2 | 10.9 | 10.0 | +0.8 | 0.55 | 0% |
| 2025 | 26 | 7 | 240 s | 52.7 | 51.1 | 12.0 | 10.3 | +1.6 | 0.77 | +50% |
17-23 in the same seasons: line minus actual is -2.4, -0.1, -0.4, -0.8, -1.2 (the line is, if anything, too low there).
Findings:
- The direction is the same in all five seasons: at 24+ the books leave 11 to 12 points for the last quarter and the game scores 8 to 11, so the line is 0.8 to 3.3 points too high, 1.5 on average (105 games). In the 17-23 band it is not.
- No data reason separates the good seasons (2022, 2023, 2025) from the weak ones (2021, 2024): books in the median (6 to 11, and 2025 passed with 7 while 2021 failed with 10), snapshot spacing and delay (208 to 255 s in every season), and the line level (47 to 53) show no pattern.
- The seasons are not significantly different from each other: under wins of 9, 13, 16, 12, 20 of 17, 17, 23, 22, 26 against a pooled 67% give a chi-square of about 5 on 4 degrees of freedom (p near 0.3). With 17 to 26 games a season the standard error of the mean Q4 points is about 0.8 to 1 point, as big as the season gaps.
- The largest gap (2022, +3.3) comes from a low-scoring Q4 average of 7.8; it is the one season that looks like luck in the good direction.
Reading: this is consistent with one modest real effect of about 1.5 points plus season noise, and equally with a smaller effect plus luck. The forward record is what separates them.
