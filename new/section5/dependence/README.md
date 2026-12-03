# Does a paid GradeSQL score predict its siblings?

On 180 BIRD questions, the joint model estimated 36.68 all-zero questions for observed-result delivery. The independent model with the **same per-candidate score probabilities** estimated 8.32. The ledger contains 39. Conditioning on the first candidate's score also lowered the held-out log loss of predicting the others in all 11 databases. Both effects concern the preselected questions with measured scores.

The joint model reduced adaptive calls from 253 to 247 for observed results and from 400 to 386 under the guard. Its own best fixed orders used the same totals. Singleton-first used 246 and 374. The results support predicting sibling scores on this panel. They do not establish a net saving from choosing the next purchase adaptively over a fixed order constructed under the same joint model.

## Prediction

Each of the 11 folds trains on the other ten databases. The two priors share the original rank and shared-label marginal fit. The joint prior adds one latent question state in which every candidate scores zero. It compensates in the other state to keep every marginal unchanged. The state weight is a fraction of the smallest candidate zero probability. The fold fits that fraction by categorical vector likelihood. The fraction ranges from 0.40 to 0.49 over the 33 endpoint/fold fits. A paid positive score rules out the all-zero state. A paid zero raises its probability according to which candidates have already been queried. All unread candidates are legal actions under both models.

| Delivery | Actual all-zero | Expected, independent / joint | All-zero Brier, independent / joint | Sibling log loss, independent / joint |
|---|---:|---:|---:|---:|
| Observed result G | 39 | 8.32 / 36.68 | 0.1957 / 0.1696 | 0.8047 / 0.7177 |
| Guarded result G | 39 | 8.45 / 36.73 | 0.1950 / 0.1700 | 0.8203 / 0.7421 |
| Exact SQL R | 39 | 7.89 / 37.20 | 0.1969 / 0.1702 | 0.8248 / 0.7466 |

The Brier score averages squared errors for the binary all-zero event across questions. Sibling log loss uses one common paid observation, source position one. Each policy predicts the three-way score category of every other candidate, and each question contributes its mean negative log probability in nats. Lower is better for both losses. The all-zero Brier score improved in 9 of 11 databases for each endpoint. Sibling log loss improved in 11 of 11. The folds share training data. Individual fold sizes, forecasts and metrics are in summary.json.

## Paid calls

Each row covers the same 180 questions and the same 977 archived leading scalars. A call reveals a candidate's actual score. The three modeled values 0, 0.5 and 1 guide ordering. Every stop uses the observed score at full precision and permits **every** unread value in [0,1]. Each arm keeps the exhaustive verifier's earliest-original tie rule.

| Delivery | Source | Singleton | Independent greedy / fixed / fixed with skips / adaptive | Joint greedy / fixed / fixed with skips / adaptive |
|---|---:|---:|---:|---:|
| Observed result G | 353 | 246 | 253 / 253 / 253 / 253 | 247 / 247 / 247 / 247 |
| Guarded result G | 431 | 374 | 400 / 399 / 399 / 400 | 386 / 386 / 386 / 386 |
| Exact SQL R | 456 | 456 | 456 / 456 / 456 / 456 | 456 / 456 / 456 / 456 |

The fixed planner chooses its permutation before receiving a score and stops at the first certificate. The fixed-with-skips variant can omit hard-infeasible contenders. Both use the same prior as their adaptive comparator. Greedy uses the next step's stopping probability, label count and contender count, in this order. Adaptive minimizes total expected calls under its model by considering feedback for every unread candidate. Hard-infeasible candidates are included in the adaptive menu. The joint posterior uses all queried scores. In this particular model, a score of one that rules out a later candidate also rules out the all-zero state. The winner set still treats the unobserved range as continuous.

* Against the matched independent adaptive arm, joint adaptive saved six observed-result calls on one question. Under the guard it saved 15 on six questions and added one on a seventh.
* Against its own best fixed arm, joint adaptive used the same number of calls on every observed-result and exact-SQL question. Under the guard it saved one on Q311 and added one on Q1466. The one-step joint greedy bill equaled joint adaptive on every question for all three endpoints.
* Against singleton-first, joint adaptive saved five observed-result calls on five questions and added six on six others. Under the guard it saved six on six and added 18 on 18. The gate was originally chosen to test singleton-first.
* Q1041, european_football_2, accounts for the entire six-call observed-result gain against independent adaptive. The first seven candidates share one cached result, and all eight scores are zero. Both adaptive priors bought the second candidate first. The joint model then bought the eighth, certifying the shared result. The independent arm needed all eight. The joint fixed order made the same two purchases. Singleton-first bought the eighth alone.

The 1,354 remaining BIRD arrivals take identical source-order fallback. Their contribution to each arm difference is zero. Of those arrivals, 852 observed-result, 539 guarded and 80 exact-SQL requests have a cache certificate at zero calls. Absolute bills for the others are unknown. Thus the joint-versus-independent adaptive differences per 100 of all 1,534 arrivals are 0.39 fewer observed-result calls, 0.91 fewer guarded calls and zero exact-SQL difference. These differences do not measure latency.

## Reproduce

Use the release's numeric reviewer package. The argument to --artifact is the directory that contains new/bird-purchase-order/evidence. Python 3.12 and 3.14 were checked. Only the Python standard library is needed.

```sh
python3 replay.py --artifact /path/to/reviewer-package --output /tmp/score-dependence
python3 verify.py --artifact /path/to/reviewer-package --output /tmp/score-dependence
cmp summary.json /tmp/score-dependence/summary.json
cmp decisions.jsonl /tmp/score-dependence/decisions.jsonl
cmp verified.json /tmp/score-dependence/verified.json
```

replay.py verifies the three input SHA-256 hashes before fitting. It reads the original paired ledger. planner.py is the earlier exact-certificate implementation, extended in replay.py to condition on observations. summary.json records 33 fold fits and all paired call decompositions. decisions.jsonl records each question/endpoint forecast and its ten policy paths, with zero-based representative indices. verify.py independently rebuilds the labels from the capture's SQL and result hashes and reads the original acquired floats from scores.json. It checks the ledger forecasts, all empirical prefixes, all aggregate costs and finite model optima. See verified.json for counts.

PROTOCOL.md records the prior exposure and the test chosen before this comparison. This was one retrospective dependence sensitivity on a gate accounting for 180/1,534 arrivals. A changed first-purchase order under a joint prior can explain savings even when observing the paid value adds no net benefit over a fixed order. The data do not estimate general service-time savings or the performance of other dependence models.
