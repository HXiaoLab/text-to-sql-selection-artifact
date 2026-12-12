# Measured latency and round sensitivity

After the main replay and [paper table export](../paper_tables.py), run from the artifact root with the same results directory. The five output filenames must be unused.

```sh
python3 -B workloads/latency.py --results results --output results/workloads
```

The [protocol](../STRUCTURE_PROTOCOL.md) retains all 240 service blocks and 31,680 requests. The script checks the 132 question IDs, planned offsets across all five arms, observed arrival rates, paired arm order, eight rounds, and 317,018 dispatched calls. It checks each block against `checks/rounds.csv` and `a100/judges.json`, each arm against `checks/means.csv`, and the 36 contrasts against `checks/contrasts.csv` and the original replay. Counts include work outstanding at delivery.

## Reading the CSV files

- `latency-blocks.csv` gives one row per 132-request block. `latency-arms.csv` pools the eight blocks of one arm, size and prompt protocol, giving 1,056 requests per row. `rate_qps` is the offered arrival rate. `calls` totals dispatches and `calls_per_round` normalizes them to 132 requests.
- Mean latency in milliseconds runs from the planned arrival to delivery. Its three terms are arrival slip, admission wait and elapsed time after admission. The last term includes work beyond inference. Each p50, p95 and p99 selects the observed request duration at one-based rank ceil(p × n) after sorting all n durations. The pooled quantiles use all 1,056 requests together.
- `latency-round-contrasts.csv` and `latency-contrasts.csv` give the six prespecified comparisons per configuration by round and across rounds. Each difference is left minus right. A positive latency difference means the left arm took longer. Each quantile difference subtracts two arm quantiles at the same percentile. It does not describe a percentile of paired request differences.
- Positive, zero and negative counts refer to the sign of the mean latency difference in each round, determined from integer nanosecond totals. `omit_1_ms` through `omit_8_ms` give the mean paired difference after omitting an entire round. `loo_min_ms` and `loo_max_ms` bound these eight estimates. A range containing zero rules out a stable sign under this check. The separate round and database columns retain the [original 95% bootstrap intervals](../a100/judges/README.md).
- `latency-directions.csv` counts rounds in which cross-group first raises mean latency for R and lowers it for G, relative to source order. Each round indicator is one only when both strict inequalities hold. The two marginal counts can differ from the joint count.

## Limits of the observations

Both directions occur together in 47 of 48 rounds. The exception is round eight at 14B with one prompt order. Only this configuration has deletion ranges spanning zero, for both order comparisons and for Full minus source-order R. At 32B with both prompt orders, cross-group first raises mean R latency by 177.0 ms but lowers its pooled p99 by 128.8 ms. These percentiles describe the recorded arrivals. Repeated questions and eight rounds give limited evidence about rare delays. Arrival rates differ across sizes and prompt protocols. The decomposition locates elapsed time without identifying its cause.
