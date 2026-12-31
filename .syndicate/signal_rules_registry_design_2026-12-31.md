# Signal rules registry (2026-12-31, Bet scoring owner; display side, default off)

`syndicate/features/shared/signal_rules_registry.json` + `signal_rules.py`. Definitions once (fresh, started, edge, proven, stage, first_sighting), every rule once, one `stage_of`, one `dedupe`,
one `combine_stages` (a cell colour and a rule clash: the stricter wins; a red cell holds a fired rule at Watch).

- Ids: one per rule (`canonical_id`): G1/L_ncaab_totals_first, G1/L_ncaab_totals_2h, G5/L_ncaaf_totals, and B1 + the women's probation rule are ONE rule (`B1_wncaab_totals`).
- Sport reason: a rule without one never rises above Watch (price is never the reason). Today only the blowout-under rules carry one; the sim-gap rules do not.
- Opportunity needs a record on a price someone can take with an interval lower bound above 0; consensus-fair records (G1, G5, B1, S2) earn Watch. Place needs the registered forward test to pass.
- Mirrors: rules defined elsewhere (`bet_slip.RULES`, board `suggested`, college C3/C4r) are copied, never moved; `tests/test_signal_rules.py` fails on drift from `bet_slip.RULES`. `order_path: reads` marks the ones an order path reads (board_suggested, college_live_C3_C4r); reading the registry directly would be a betting change, later.
- Not built here: serving `/api/signal-rules`, the rail reading the file (its green-to-yellow change waits for Amyn), server-held first sighting (the rail keeps it per browser today).
- Sources not found: the "-12.8% on 85 bets" men's live totals read (the repo has "-12.8%, 379 bets, z -2.11" in findings_2026-11-16_live_book_edge_readout.md, a different read) and B1 "+11% [-4, +24] at real prices on ~190 games".

## Audit pass (2026-12-31, against the audit thread's findings 1, 3, 4, 5, 6, 13, 14 and the three rule tables at 9de20c30a)
`definitions.as_found` records, for proven, fresh (and absent-default semantics), fair, push/void/ROI, price band, EV floor and suggested: every current value with its file, the one proposed, and why. Nothing changes behaviour.
Added as mirrored entries (kind gate/grade/label/readout/signal, file, switch, default, evidence; they colour nothing): cell_grades_status_for, live_cell_gate_trip, live_cell_gate_rearm, live_maker_only, scale_gate, cheat_sheet_trust_labels, ask_graded_headline, signal_score_counts, price_ev_calibration.
Order-path mirrors (`order_path: reads`): board_suggested, college_live_C3_C4r, live_cell_gate_trip, live_cell_gate_rearm, live_maker_only, price_ev_calibration. Moving any to read the registry is a betting change.
Vocabulary: All possible bets / Watch / Opportunity for betting / Place this bet; the board's opportunity_gate lane is called "board lane" in display text (finding 13).
Entries are from the audit's code reading; I did not re-verify each file:line. Still to add from the tables (not needed for stages): the remaining execution caps (X6-X34), grading rows, data/model rules.
