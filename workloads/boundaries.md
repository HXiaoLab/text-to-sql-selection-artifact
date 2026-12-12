# GradeSQL scores and service timing

The [follow-up protocol](../BOUNDARY_PROTOCOL.md) records which observations were known before these checks. The [offline replay](../README.md) writes the four files below into `results/boundaries/`, alongside six [Copeland reports](orders.md) and two [snapshot reports](../source/snapshots/README.md). To regenerate just these four files after a complete replay, use an unused output directory from the package root.

```sh
python3 -B workloads/endpoints.py --results results --output separate-check
python3 -B workloads/chronology.py --results results --output separate-check
```

## When can R stop scoring?

[The GradeSQL check](endpoints.py) rebuilds the [eligible inputs](grade.md) in source order and matches their hashes to the archived scores. Each distinct eligible SQL has its own input on these lists. A singleton wins before scoring. With multiple inputs and independent score bounds of [0, 1], an unseen candidate can still win while the highest observed score is below one. The first score of one settles the winner because source order breaks ties.

`grade-prefixes.csv` records one row per BIRD question. The question index `q` starts at zero. The first exact one has a one-based position `first_one`, blank when absent. The check reconciles the required prefix length and savings with `results/workloads/grade-questions.csv` on all 1,534 lists. It counts exact stored values without rounding.

`grade-endpoints.csv` aggregates by stopping condition. Singleton status takes precedence over the value of the recorded score.

| Condition | Lists | Full scores | R scores | Saved |
|---|---:|---:|---:|---:|
| Singleton | 80 | 80 | 0 | 80 |
| One before the last input | 1,051 | 5,671 | 1,746 | 3,925 |
| First one at the last input | 48 | 218 | 218 | 0 |
| No score of one on a list with multiple inputs | 355 | 1,926 | 1,926 | 0 |
| Total | 1,534 | 7,895 | 3,890 | 4,005 |

Full records 4,162 zeros, 3,443 ones and 290 interior scores. The maximum is tied on 1,186 lists. Early hits of one account for 3,925 of 4,005 saved scores (98.0%). This calculation explains the stops under the observed bounds and tie rule. It cannot establish why the scores reach one or how often another verifier would do so.

## How much do consecutive rounds matter?

[The timing check](chronology.py) reads the [service records](../a100/judges/service.json.gz) in acquisition order and verifies each block mean against the [latency replay](latency.md). A block contains 132 requests for one policy. In `service-order.csv`, `block` counts from one across all 240 blocks, `position` counts from one within the five policies of a round and `pair` identifies rounds 1–2, 3–4, 5–6 or 7–8 within a configuration. The second round of each pair reverses the first round's policy order. Other configurations can intervene.

Figure 6 follows blocks 141–160 at 14B. Blocks 146–155 cover both prompt orders in rounds seven and eight. The next two blocks use one prompt order, first cross-group G and then source-order R. Proximity in the run sequence gives a reason to examine sensitivity to these rounds. The records cannot isolate the cause of the delays.

`service-pair-omissions.csv` reports mean latency in milliseconds per request for the left policy minus the right policy. Each of the 36 contrasts uses 1,056 requests per policy. Each omission removes both matched rounds from both policies, leaving 792 requests per policy. The four omission estimates average to the all-round mean. The minimum and maximum describe the range across deletions. `changes_sign` marks any strict reversal relative to the original mean. `contains_zero` checks whether the range includes zero.

Three contrasts change sign, all at 14B with one prompt order. They compare Full with source-order R, and cross-group first with source order under each contract. Removing rounds seven and eight changes Full minus source-order R from −309.1 to +154.2 ms. With both prompt orders, the source-order R minus G difference shrinks from 1,775.9 to 320.6 ms. The primary estimates retain all rounds. The deletion ranges measure sensitivity to these recorded periods and carry no confidence level.
