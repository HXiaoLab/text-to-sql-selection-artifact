# Paid comparisons on frozen Copeland lists

Run the [analysis](orders.py) from the artifact root with Python 3.11 or newer and NumPy. The output directory may already exist if none of the six output names is in use.

```sh
python3 -B workloads/orders.py --output orders-check
```

The [protocol](../BOUNDARY_PROTOCOL.md) covers 132 [frozen lists](../a100/judges/pools.json.gz), with 12 per database and 605 distinct SQL candidates counted within questions. The 1,129 unordered pairs cost one judge call each under `single` and two under `dual`. Each checkpoint reveals a whole pair. Costs exclude speculative dispatches. The [recorded service analysis](latency.md) handles elapsed time separately.

## Evaluation order

The script constructs all schedules before examining judgments. In `source`, pairs follow lexicographic order of zero-based candidate indices (i, j) with i < j. In `cross` and `within`, a stable partition moves different-group and same-group pairs first, respectively. The `reverse` schedule reverses the source pair list. For `seed0` through `seed15`, each question sorts its pairs by increasing SHA-256 digest of the ASCII string `order-v1|seed|question|i|j` using decimal integers. The resulting pair order is shared across configurations and contracts. Every order retains source tie priority.

For each prefix, including entry, the [checker](../a100/judges/replay.py) compares feasible champions from subset constraints, enumeration of reachable scores and integral flow. R stops at the first unique SQL champion. G stops at the first single result group among feasible champions and returns its earliest feasible candidate. The replay verifies R's SQL and G's result group against the exhaustive winner, then reconciles the two original schedules with the earlier replay. It checks 15,840 original decisions per contract across six settings and 20 orders.

Source used the fewest R calls and cross-group first used the fewest G calls in each of the six settings among these orders. The aggregate directions need not hold together on each question. At 32B with both prompt orders, cross-group first increased R and decreased G on 17 of 67 mixed lists. It decreased both on 13, increased both on two and left both unchanged on 17. On the other 18, only one contract changed.

## Direct credit changes the rule

The dual-prompt variant adapts the same-result credit step in [CHASE-SQL Algorithm 3](https://arxiv.org/pdf/2410.01943#page=6). It retains our candidates, frozen delivery groups, judge and prompt judgments across groups. For each of the 345 same-group pairs, assign each endpoint one known win at entry, replacing the original two judgments for that pair. All candidates still compete. The other 784 pairs retain both votes. Removing credited pairs leaves the same paid sequence in source and cross-group first. The script checks that sequence, the first stopping costs and both choices on every list. These two schedules contribute 792 checks per contract, including the duplicate sequences.

| Judge size | Paid Full | Paid R | Paid G | Full SQL changes | Full result group changes |
|---|---:|---:|---:|---:|---:|
| 7B | 1,568 | 1,260 | 1,234 | 20 | 2 |
| 14B | 1,568 | 1,174 | 1,168 | 19 | 4 |
| 32B | 1,568 | 1,136 | 1,124 | 22 | 2 |

Each change count compares the two exhaustive rules on the same 132 lists. The 690 fewer paid Full calls follow from the new scoring rule. Only differences between a rule's own Full and its certified stops measure savings under that rule.

## Execution status and outputs

The script verifies all 605 archived success bits against the [Mini-Dev transfer records](../schedules/bird-transfer.jsonl.gz) in order of first SQL occurrence. The 60 lists with every candidate successful contain 30 mixed lists. The other 72 contain 37 mixed lists. The [snapshot audit](../source/snapshots/check.py) confirms that the same 60 lists have complete results on full development, despite one difference in candidate success status across snapshots. Both slices retain all candidates and use the frozen full-development delivery groups. In both slices the aggregate R increase and G decrease persist across all six settings and all eleven single-database omissions. These retrospective checks describe this sample.

- `orders-questions.csv` gives calls and zero-based choices for each list, rule, configuration and order. The database index is local. A mixed list has more than one group and fewer groups than candidates.
- `orders-totals.csv` sums each workload, including every pseudorandom draw. The gap is R minus G. The entry component sums that difference on lists where G stopped before any call. The remainder is `after`. The change columns compare a rule's Full to original Full.
- `orders-random.csv` reports the mean, minimum and maximum of the 16 draw totals for each contract. Ranges measure sensitivity to these fixed permutations.
- `orders-joint.csv` cross-tabulates signs on mixed lists under the original rule. Changes are cross-group first minus source. The first sign refers to R, the second to G. For example, `up_down` counts lists on which R increased and G decreased.
- `orders-slices.csv` gives original-rule calls and signed changes on the two execution slices. The min and max fields are the extremes of each total change after omitting one database. The `both` field counts omissions with strictly positive R and strictly negative G changes. `orders-omit-db.csv` lists all such recalculations, including any ties or reversals.
