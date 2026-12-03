# External result on the complete BIRD dev frame

After the rule freeze (1e711e2), roster freeze (5da9b0a) and blind capture seal (0d4e6dd), one pinned GradeSQL-Spider 7B FP16 worker scored the 977 distinct leading inputs on the 180-request trigger union. All 1,534 natural arrivals and all eight original OmniSQL-7B slots are in the denominator. All deltas below equal original source-order calls minus singleton-first calls. This comparison measures calls to reproduce an execution result selected by the frozen verifier.

| Endpoint | Triggered | Improved / tied / worse inside trigger | Source → new calls inside trigger | Gross saved / added | Net | Net per trigger (95% DB CI) | Net per 100 arrivals (95% DB CI) |
|---|---:|---:|---:|---:|---:|---:|---:|
| guarded | 73/1,534 | 26 / 31 / 16 | 167 → 110 | 73 / 16 | +57 | +0.781 [+0.380, +1.333] | +3.716 [+1.672, +6.343] |
| materialized | 168/1,534 | 62 / 71 / 35 | 353 → 246 | 142 / 35 | +107 | +0.637 [+0.372, +0.966] | +6.975 [+4.011, +11.191] |

## Guarded endpoint

The trigger incidence was 4.76% (cluster 95% interval 3.49% to 6.07%). All 11 databases contribute triggers. Signed differences within triggers (calls → requests) were -1 → 16, +0 → 31, +1 → 6, +2 → 8, +3 → 7, +5 → 2, +6 → 1, +7 → 2.

All leading scores were zero in 14/73 triggered requests (19.2%). The singleton scored zero in 50 cases including the all-zero pools. The largest observed loss was 1 and the largest win 7 calls. Gross contributions by score group are listed below.

| Score group on trigger | Requests | Gross savings | Added calls | Net |
|---|---:|---:|---:|---:|
| all zero | 14 | 44 | 0 | +44 |
| singleton positive | 23 | 0 | 16 | -16 |
| singleton zero others positive | 36 | 29 | 0 | +29 |

Leaving one database out gave +2.837 to +4.288 calls per 100. Removing one largest gain leaves +50 net calls (+3.262 per 100). Of 20,000 database resamples, 0 had no trigger.

| Database | Arrivals | Triggers | All-zero triggers | Gross savings | Added | Net |
|---|---:|---:|---:|---:|---:|---:|
| california_schools | 89 | 5 | 3 | 16 | 0 | +16 |
| card_games | 191 | 7 | 1 | 5 | 3 | +2 |
| codebase_community | 186 | 15 | 4 | 11 | 2 | +9 |
| debit_card_specializing | 64 | 5 | 0 | 3 | 1 | +2 |
| european_football_2 | 129 | 1 | 0 | 1 | 0 | +1 |
| financial | 106 | 5 | 1 | 6 | 0 | +6 |
| formula_1 | 174 | 8 | 1 | 14 | 2 | +12 |
| student_club | 158 | 6 | 0 | 1 | 3 | -2 |
| superhero | 129 | 3 | 2 | 5 | 0 | +5 |
| thrombosis_prediction | 163 | 12 | 1 | 8 | 3 | +5 |
| toxicology | 145 | 6 | 1 | 3 | 2 | +1 |

## Materialized endpoint

The trigger incidence was 10.95% (cluster 95% interval 10.11% to 11.88%). All 11 databases contribute triggers. Signed differences within triggers (calls → requests) were -1 → 35, +0 → 71, +1 → 26, +2 → 16, +3 → 9, +4 → 4, +5 → 3, +6 → 2, +7 → 2.

All leading scores were zero in 37/168 triggered requests (22.0%). The singleton scored zero in 121 cases including the all-zero pools. The largest observed loss was 1 and the largest win 7 calls. Gross contributions by score group are listed below.

| Score group on trigger | Requests | Gross savings | Added calls | Net |
|---|---:|---:|---:|---:|
| all zero | 37 | 96 | 0 | +96 |
| singleton positive | 47 | 0 | 35 | -35 |
| singleton zero others positive | 84 | 46 | 0 | +46 |

Leaving one database out gave +5.480 to +7.631 calls per 100. Removing one largest gain leaves +100 net calls (+6.523 per 100). Of 20,000 database resamples, 0 had no trigger.

| Database | Arrivals | Triggers | All-zero triggers | Gross savings | Added | Net |
|---|---:|---:|---:|---:|---:|---:|
| california_schools | 89 | 10 | 2 | 15 | 1 | +14 |
| card_games | 191 | 22 | 5 | 13 | 6 | +7 |
| codebase_community | 186 | 19 | 4 | 10 | 1 | +9 |
| debit_card_specializing | 64 | 7 | 0 | 3 | 1 | +2 |
| european_football_2 | 129 | 18 | 8 | 31 | 1 | +30 |
| financial | 106 | 14 | 3 | 16 | 2 | +14 |
| formula_1 | 174 | 16 | 2 | 21 | 7 | +14 |
| student_club | 158 | 18 | 3 | 8 | 6 | +2 |
| superhero | 129 | 12 | 3 | 7 | 1 | +6 |
| thrombosis_prediction | 163 | 19 | 5 | 10 | 5 | +5 |
| toxicology | 145 | 13 | 2 | 8 | 4 | +4 |

## Prespecified exposure sensitivities

| Frame | Endpoint | Arrivals | Triggers | Gross saved / added | Net per 100 (95% DB CI) |
|---|---|---:|---:|---:|---:|
| omit formula 1 and european football 2 | guarded | 1231 | 64 | 58 / 14 | +3.574 [+1.342, +6.829] |
| omit formula 1 and european football 2 | materialized | 1231 | 134 | 90 / 27 | +5.118 [+3.098, +8.134] |
| previously enrolled 600 | guarded | 600 | 30 | 26 / 5 | +3.500 [+0.667, +7.167] |
| previously enrolled 600 | materialized | 600 | 66 | 67 / 10 | +9.500 [+4.167, +15.615] |
| remaining 934 | guarded | 934 | 43 | 47 / 11 | +3.854 [+0.942, +7.834] |
| remaining 934 | materialized | 934 | 102 | 75 / 25 | +5.353 [+1.561, +10.423] |

## Costs, fidelity and limits

Cold evidence collection issued 8,458 distinct initial SQL reads and 8,514 guard validations. The SQL stage used 842.6 s of elapsed wall time with two CPU processes. The initial reads had 304 execution failures, of which 8 timed out. The highest tier was nonempty for 1,494 arrivals, empty for 34 and failure for six. There were 15 disagreements during guard rechecks. Both serving policies reuse these exact captures.

Distinct purchased prompts ranged from 447 to 5,334 input tokens (median 1,794). There were 977 successful fresh scalar acquisitions, 2 separate full native validation calls and 0 retried attempts. Synchronized scalar time summed to 3585.7 s; these are acquisition diagnostics and cannot be used as paired service wall times. The pinned publisher double-ranker selected the same original slot for all 180 scored pools, including both limiting assignments to unmeasured lower tiers. Full publisher decoding agreed exactly on 2/2 independently selected input checks.

The outside-union requests have an exact zero paired difference because both orders there are identical. Absolute costs for unscored competitive pools remain unknown. Reported all-zero frequencies cover triggered requests for the named endpoint only. Both algorithms preserve the complete ordered observed typed output under the specified guard. No external gold target is consulted. This does not establish semantic correctness, latency, deployment benefit or generator/training independence. The 95% intervals resample all arrivals within 11 database clusters; the complete finite release has no enrollment sampling error.
