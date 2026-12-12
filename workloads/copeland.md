# Copeland work by candidate structure

The [analysis](copeland.py) follows the [protocol](../STRUCTURE_PROTOCOL.md) on 132 BIRD questions, each with up to five distinct SQL candidates. Run from the package root after the A100 replay, using a directory in which the six output names are unused.

```sh
python3 -B workloads/copeland.py --results results --output separate-check
```

## Lists and orders

Before inspecting judgments, count the distinct SQL candidates (`m`) and result groups (`g`) on each list. Each failed execution has its own SQL-specific group. The four strata are `single` (m = 1, 2 lists), `unanimous` (1 = g < m, 25), `distinct` (1 < g = m, 38) and `mixed` (1 < g < m, 67). These labels concern results on one snapshot. The separate `frozen.mixed` count in `judges.json` concerns variation in execution accuracy.

Cross-group first stably moves comparisons between different groups ahead of the rest. It changes the sequence on 61 mixed lists. The other six mixed lists already have this order. On distinct lists, a unique possible result group implies a unique possible SQL winner, so the two contracts stop together.

The [first-stop checker](../a100/judges/paired_replay.py) replays both orders on each frozen vector and each complete served Full vector. It reveals one vote per pair for `prompts=single` and both votes together for `dual`. Ties favor earlier SQL in source order. The script checks every served decision and call count against `paired-checks.csv`, and totals against `paired-summary.csv` and `judges.json`. Work counts the calls revealed in replay. Speculative dispatches and elapsed time belong to the [service analysis](latency.md).

## Outputs

- `copeland-questions.csv` gives one row per question, model size, prompt protocol and vector. Round 0 denotes the frozen vector. Rounds 1–8 use the Full records. `db` is a local database index.
- `copeland-frozen.csv`, `copeland-rounds.csv` and `copeland-omit-db.csv` aggregate by stratum, including an `all` row. The last file removes each database in turn from the frozen panel, leaving 120 questions per configuration. `changed_schedule` counts actual sequence changes. Each order's `gap` is R minus G, and `strict` counts positive gaps. Each `delta` is cross-group first minus source order. The `up`, `tie` and `down` counts include every question in that row.
- `copeland-round-signs.csv` and `copeland-db-signs.csv` report ranges and sign counts of total deltas over eight rounds or eleven omissions. `both` counts cases with positive R and negative G deltas together. All six configurations retain both signs in all rounds and omissions for the full panel. Individual mixed lists can go either way. The deletion ranges describe sensitivity on reused data.

## Independent check

The [replay](../a100/judges/replay.py) compares feasible winners from subset constraints, reachable score vectors and [integral flow](../a100/judges/flow.py). For a target, grant it all incident pending wins. Of u pending votes, let h remain between rivals. Each such vote supplies one unit to either endpoint. Each rival can receive at most the target's final score minus its current score, less one if it wins ties against the target. A negative capacity rules the target out. Otherwise it can win exactly when the flow routes all h units.

The implementation allocates m + h + 2 vertices and 3h + m − 1 forward arcs when h is positive. Each breadth-first augmentation sends one unit. Including setup, testing all m targets at one state takes O(m(u + 1)(m + u)) worst-case time and O(m + u) temporary space per network. This bound covers the flow check alone. The offline replay also enumerates score vectors and subsets. No speedup or larger-list performance was measured.
