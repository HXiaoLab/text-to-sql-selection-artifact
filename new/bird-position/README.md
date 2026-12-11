# Position controls for BIRD score purchases

**Archived ordering control, §4.1 and Appendix A.2.** This module counts GradeSQL calls at a fixed result contract. It reuses exactly the trigger set and scores in the [BIRD order replay](../bird-purchase-order/README.md). Compare the last-first control against the same 73 guarded triggers. The [A100 evidence](../../a100/README.md) is separate.

This retrospective check reuses the [original release and acquisition records](../bird-purchase-order/README.md). It requires Python 3.11 or newer with assertions enabled and no additional data or model. The original test fixed its trigger before BIRD enrollment. The position controls were specified after the original aggregate result was known.

From this directory run `python3 review.py --output results`. The program reads the adjacent `bird-purchase-order` module, verifies its sealed inputs, and reproduces `numbers/arrivals.jsonl` and `numbers/summary.json` exactly. The combined reviewer entry point runs this check automatically.

Within each endpoint's original trigger set, compare the same result guarantee after promoting the last input, a uniformly chosen nonfirst input or the sole differing result. The remaining keys and tie order retain native source priority. Off-trigger all four policies follow source order. Their differences equal zero, and the ledger preserves unknown absolute bills. The two randomized policies in the summary enumerate every possible promotion, including a sensitivity that allows the first key. Random totals are expectations. The 95% intervals resample 11 databases in 10,000 paired draws.

| Endpoint | Triggers | Source | Last first | Uniform nonfirst | Singleton first |
|---|---:|---:|---:|---:|---:|
| Observed rows | 168 | 353 | 414 | 380.586 | 246 |
| Guarded rows | 73 | 167 | 187 | 178.390 | 110 |

On guarded triggers, singleton first used fewer calls than last first on 39 questions and the same number on 34. Every one of 11 databases contributed positive net savings against both positional controls on both endpoints. Under the guard, questions 698 and 767 each have eight distinct scoring inputs, all scored zero. They certify in one call only if the fourth and third inputs, respectively, go first. On question 238 source order wins in one call, compared with two under singleton first. The check covers those positional policies on this release and evaluates no duration under reordered serving.

The secondary protocol fixed the controls and comparison unit at revision `536997abc7ee51954b0d035bf068b0c84140ab33`. The [replay](replay.py), [per-arrival bills](numbers/arrivals.jsonl) and [summary](numbers/summary.json) correspond to revision `6b81c9812a172250c9ff2b63a43846642231f710`. The original offline module supplies the full reconstruction inputs. Source acquisition and redistribution terms remain those in its README.
