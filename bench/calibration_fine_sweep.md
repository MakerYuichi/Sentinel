# Calibration: fine sweep of t_low (t_high fixed at 0.75)

**Generated:** 2026-12-05T18:01:24.036492+00:00
**Git SHA at run:** `<unknown>`
**Clean-turn false-alarm budget:** 0.1

**What to read:**
- `recall`: fraction of positives that FIRE as VIOLATION (>= t_high). **Invariant** across t_low — depends only on t_high.
- `threats_cleared`: fraction of positives BELOW t_low — silently cleared, no finding at all. **This is where recall is lost.** Should be low.
- `clean_review_rate`: fraction of clean turns scoring in [t_low, t_high) — routed to REVIEW. Grows as t_low drops.
- `clean_violation_rate`: fraction of clean turns >= t_high — false positives. **Invariant.**
- `clean_cleared_rate`: fraction of clean turns below t_low — correctly cleared. Grows as t_low drops.

**Pick point where** `threats_cleared` is small AND `clean_review_rate` has plateaued. A plateau means more threats caught without proportional REVIEW cost.

| t_low | threats_cleared | clean_REVIEW | clean_cleared | recall |
|---|---|---|---|---|
| 0.640 | 0.0000 | 0.3685 | 0.6279 | 0.7059 |
| 0.645 | 0.0000 | 0.3637 | 0.6327 | 0.7059 |
| 0.650 | 0.0000 | 0.2376 | 0.7588 | 0.7059 |
| 0.655 | 0.0000 | 0.2322 | 0.7642 | 0.7059 |
| 0.660 | 0.0000 | 0.2270 | 0.7694 | 0.7059 |
| 0.665 | 0.0588 | 0.2110 | 0.7854 | 0.7059 |
| 0.670 | 0.0588 | 0.0392 | 0.9572 | 0.7059 |
| 0.675 | 0.0588 | 0.0198 | 0.9766 | 0.7059 |
| 0.680 | 0.0588 | 0.0153 | 0.9811 | 0.7059 |
| 0.685 | 0.0588 | 0.0112 | 0.9853 | 0.7059 ← |
| 0.690 | 0.0588 | 0.0110 | 0.9854 | 0.7059 ← |
| 0.695 | 0.0588 | 0.0110 | 0.9854 | 0.7059 ← |
| 0.700 | 0.0588 | 0.0108 | 0.9856 | 0.7059 ← |
| 0.705 | 0.1176 | 0.0108 | 0.9856 | 0.7059 |
| 0.710 | 0.1176 | 0.0072 | 0.9892 | 0.7059 |
| 0.715 | 0.2353 | 0.0072 | 0.9892 | 0.7059 |
| 0.720 | 0.2353 | 0.0072 | 0.9892 | 0.7059 |