# BIRD Copeland judgments and repeated A100 service

Run the following command from the artifact root with Python 3.11 or later and NumPy installed. Use a new output path.

```sh
python3 -B a100/judges/replay.py --output judges.json
```

This offline replay checks the stopping decisions and recomputes the statistics from recorded observations. It requires no GPU, model download, SQL text or database. It does not rerun model inference or measure new latencies.

## Reading the output

| Evidence | Field in the output |
|---|---|
| Fixed-order bills, both schedules and both prompt protocols (Tables 2 and 4) | `frozen.judges[model][mode]`, including `source`, `cross` and `full` |
| One-direction pruning, reversed winners and cycles | `frozen.judges[model].diagnostics` |
| Calls on pools that admit a row decision at entry (Figure 3) | `frozen.judges[model].dual.source.entry` |
| Live order effects, paired clocks and confidence intervals (Figures 4–5, Table 5) | `live.timing` for all 36 contrasts and `live.blocks` for individual rounds |
| Exhaustive execution accuracy (Table 7) | `frozen.baselines` and `frozen.judges[model][mode].gold`, including rescues and harms against the one-direction selector and LEVER |
| Mismatches against frozen and separately served references (Table 9) | `live.drift` with 2,112 deliveries per contract per configuration |
| Plot inputs | `plot_data` contains the three Copeland entries of Figure 3 and all of Figures 4–5 |

Model keys are `7`, `14` and `32`. In `single` each unordered pair incurs one call in its frozen prompt orientation. In `dual` the service submits both orientations, charges each direction and checks the certificate at the pair boundary. Each directed win contributes one point. Ties favor the earliest source text. Cross-group order stably moves pairs with different result labels ahead of within-group matches. The pruning comparison retains the earliest candidate in each group and reuses surviving matches.

In `live.timing`, positive A minus B means B was faster. Percentage savings divide by A. For Figure 4 the plotted change is cross-group first minus source, divided by source. For Figure 5 the reduction is exact text minus rows, divided by exact text. The median of the eight round percentages and the percentage based on pooled means use different denominators. The primary paired mean difference includes every round, including the slow 14B rounds.

## Measurements and replay

The panel comprises 12 five-draw DPC pools from each of 11 BIRD databases. There are 605 distinct texts within pools and 1,129 unordered pairs. The judges are greedy BF16 Qwen2.5-Coder-Instruct models served with automatic prefix caching on an A100 PCIe 80 GB using vLLM 0.11.1. No gold label enters the stopping test.

The repeated service protocol used eight paired rounds of five arms per model and orientation. The arms were exhaustive, source order for each contract, and cross-group order for each contract. Adjacent rounds reversed the arm permutation. Arms in each round shared question order and planned arrivals. One-direction loads were retained from calibration. Bidirectional loads were 90% of separately calibrated drained exhaustive throughput. See `live.rates` for the offered rates in requests per second. Compare policies within a model and orientation. Earlier two-run timing controls do not enter these estimates.

The replay checks 240 service blocks, 31,680 deliveries and 317,018 paid directions. Up to eight questions and two directions per question were in flight. A one-direction service may have one unanswered call at delivery. The replay charges it and leaves its outcome unknown to the certificate. The Hall feasibility test in `possible.py` is checked against independent enumeration of reachable win vectors. The first certifying checkpoint and the selected text are checked for each arm against the observations available on that run. Mismatches with other invocations are reported separately.

Latencies start at scheduled arrival and include admission wait. The paired 95% intervals use 10,000 percentile replicates, sampling either entire rounds or entire database clusters with all rounds retained. The timing analysis uses Python Random with seed 20261211 and database order of first appearance after sorting by question ID. Paired EX changes use NumPy default_rng with the same seed and numeric database order.

## Inputs and provenance

- `pools.json.gz` records BIRD question IDs, numeric database clusters, source-order multiplicities, positional SQLite labels, success and gold EX bits, the corresponding LEVER EX bit, and both frozen winner vectors for each model. Pair indices follow lexicographic source order. Unsuccessful results have text-specific labels.
- `service.json.gz` contains the 240 timed blocks in execution order. Each question record holds planned offset, arrival slip, admission wait and post-admission duration in nanoseconds, followed by paid directions, selected text index, frozen champion and the observed sequence of direction-index/winner-index pairs. The dual sequence interleaves the two orientations of each pair. Relative durations omit wall-clock timestamps.
- `extract.py` documents the projection from the original measurement return, frozen follow-up inputs and earlier public artifact. Custodians can use `python3 extract.py RETURN FOLLOWUP ORIGINAL_ARTIFACT EMPTY_DIRECTORY`. The extraction checks block hashes, the roster, candidate hashes and the recorded judgments. The public replay uses only the two compact files above. Original prompts, candidate queries, raw service logs and weights are excluded.

### Independent flow check for Appendix A.1

The recorded implementation enumerates subsets for pools of at most five texts. The offline verifier also checks each visited decision state by reachable win vectors and by integral maximum flow, using the [baseball elimination reduction](https://doi.org/10.1137/1008062) and [partial tournament feasibility](https://doi.org/10.1613/jair.4856). This additional implementation contributes no latency observations.

To test a candidate, give it every unread incident point. Each remaining direction between rivals supplies one unit of flow to one of its two endpoints. Rival edges to the sink have capacity equal to the candidate's best possible total minus the rival's current score, reduced by one for a rival earlier in source order. Negative capacity rules out the candidate. Otherwise it can win exactly when the network routes all remaining points. Two orientations supply two units, which may split. In-flight judgments count as unknown until observed. With p pending directions and m texts, at most p unit augmentations each scan O(p + m) edges per target. The check is polynomial in the explicitly represented directions.
