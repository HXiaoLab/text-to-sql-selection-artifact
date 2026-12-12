# Copeland judgments and service latency

Run from the artifact root with a fresh output path.

```sh
python3 a100/judges/replay.py --output results/a100/judges.json
```

The 132 BIRD questions comprise 12 five-draw pools from each of 11 databases. The pools contain 605 distinct SQL candidates counted within questions and 1,129 unordered pairs. The judges used greedy BF16 Qwen2.5-Coder-Instruct models with automatic prefix caching on vLLM 0.11.1.

## Frozen references

In `frozen.judges[model][mode]`, model keys are `7`, `14` and `32`. The `single` protocol uses one prompt order. The `dual` protocol charges both prompt orders and checks the certificate after both calls return. Each win earns a point. Ties favor the earliest SQL in source order.

- `full`, `source` and `cross` give Full, source order and cross-group first. The latter stably moves pairs with different result labels ahead of the other pairs.
- `gold` and `frozen.baselines` give EX on the common 132 questions. Gold labels play no role in stopping.
- `diagnostics` under each model covers one prompt order, including the effect of keeping the earliest candidate per result group and reusing the surviving comparisons.

## Repeated service

Each model and prompt protocol has eight paired rounds of five arms. Full, source-order R and G, and cross-group first R and G share question order and planned arrivals within a round. Adjacent rounds reversed the arm permutation. One prompt order used the calibrated arrival rates. Both prompt orders used 90% of separately calibrated drained Full throughput. See `live.rates` for requests per second.

The replay checks 240 blocks, 31,680 deliveries and 317,018 judge calls. Up to eight questions and two calls per question were in flight. With one prompt order, a call outstanding at delivery is charged and its outcome remains unknown to the certificate. The replay checks the first certifying checkpoint and the selected SQL using only available observations. The replay cross-checks [subset constraints](possible.py) against reachable win vectors and [integral maximum flow](flow.py).

- `live.blocks` retains every round, including round eight for 14B with one prompt order. Latency starts at scheduled arrival and includes admission wait.
- `live.timing` reports A minus B in ms per question. A positive value favors B. Percentages divide by A. `round_median_pct` takes the median of eight round percentages and `mean_ratio_pct` uses the two pooled means. Paired 95% intervals resample entire rounds or entire databases with all rounds retained. Timing uses 10,000 draws from Python Random with seed 20261211. Database order follows first appearance after sorting by question ID. EX uses NumPy's default generator with the same seed and numeric database order.
- `live.drift` compares each contract against frozen and separately served Full references on 2,112 deliveries per configuration. The fields `full_pair_R` and `full_pair_G` count disagreements among all 28 unordered pairs of Full rounds over 132 questions. The 3,696 comparisons reuse rounds and questions and serve as a descriptive baseline.

## Inputs

[pools.json.gz](pools.json.gz) holds question IDs, database clusters, source-order multiplicities, SQLite result labels, execution and EX bits, LEVER EX and both frozen winner vectors for each model. Failed executions have SQL-specific labels.

[service.json.gz](service.json.gz) holds blocks in execution order. Each question gives the planned offset, arrival slip, admission wait and post-admission duration in nanoseconds, then paid calls, selected SQL index, frozen winner and observed pairs of call index and winner index. Both prompt orders are interleaved by pair. The optional [extract.py](extract.py) documents projection from the original receipts.

## Holding the judgments fixed

The original frozen judgments used in the work table and the 48 served Full blocks provide separate observations. To repeat Section 7.2, use a new directory.

```sh
python3 a100/judges/paired_replay.py --output paired-results
```

For each Full request, [the checker](paired_replay.py) restores call indices even when responses arrived out of order. It checks coverage and recomputes the Copeland winner from those judgments. It then reveals only the requested comparisons in source order and cross-group first, stopping at the first certificate. For two prompt orders, both votes become visible together. The routine checks feasible winners against an enumeration of reachable scores and a flow computation. At no point does stopping use the Full winner or the earlier frozen reference.

The 132 questions, three sizes, two prompt protocols and eight rounds give 6,336 complete observations. Two schedules give 12,672 checks per contract. All R deliveries match Full's SQL and all G deliveries match its result group. The rows share questions and rounds. This is a consistency check conditional on the same judgments. A separate invocation can disagree with Full, as recorded in Table 10.

The default runner places `paired-checks.csv`, `paired-summary.csv` and `paired.json` in `results/a100/`. The detailed CSV uses indices after removing duplicate SQL. Call counts here measure the judgments revealed in replay. Table 7 uses the measured service blocks and includes dispatched work.
