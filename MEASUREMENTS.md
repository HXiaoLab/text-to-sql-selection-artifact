# Measurement notes

## Which observations are comparable?

DPC contains 132 previously inspected lists and 368 previously unjudged lists. We had inspected the result grouping of all 500. The new comparison protocol was fixed on December 12, 2026. OmniSQL contributes 1,534 lists. The first five draws form a nested comparison on the same questions. All collections use the same 11 databases. Each DPC identifier occurs in OmniSQL and four identifiers have different question wording. The repeated rounds and prompt orders are paired observations.

The four judges supply 213,648 directed judgments. A one-prompt replay uses the first decision from each pair. A two-prompt replay uses both at once. The offline check for lists up to five candidates is a wildcard lookup over possible win counts. For larger lists and asynchronous responses, the code checks whether each potential winner's rivals can accommodate the remaining wins. The order sees only completed decisions. All comparisons count one call per prompt.

## Online measurements

The main service sweep has eight configurations and nine matched rounds. One block corresponds to one configuration, policy and round. Each round has nine blocks and the same 132 arrivals per block. Configurations use the absolute rates in [the implementation](engine/live.py). Dual-prompt high rates are 90% of previously measured Full throughput. The single-prompt high rate is the archived offered rate. No fresh throughput estimate is used. A low or middle rate is one third or two thirds of that reference.

We observed 648 completed blocks across 76 contributing processes. There were 91 interrupted attempts affecting 73 blocks. Every completed block remains in the main analysis. Attempts without a completed block do not enter a latency distribution. The attempt counts support checks restricted to first attempts in a common process. The underlying causes of interruption are unknown. The arrival-to-delivery clock includes admission wait. All 839,094 dispatched calls count, including 18,341 outstanding at delivery.

For each mean difference we resample whole paired rounds and separately resample whole databases. There are 10,000 draws per interval with seed 20261212. The database weights are equal because the service sample contains twelve questions per database. We report percentile intervals, leave-one-round summaries, block position and process sensitivity. These are descriptive intervals on a small set of clusters. There is no family of null-hypothesis tests. Interpolated p95 and p99 are computed from 1,188 latencies per configuration and policy. Neither the durations of interrupted attempts nor generation or SQL execution are included.

## Independent calls to the 14B judge

Two separately started processes each completed eight rounds of the five fixed policies with one and two prompt orders. The 160 blocks contain 21,120 deliveries. The SQL identity comparison pairs each R policy with the same-round independent Full run. Within a session compare all 28 unordered pairs of Full rounds per question. Across two sessions compare all 64 pairs of Full rounds per question. The within-session and cross-session rates reuse observations. See `diagnostics/processes.csv` for both prompt protocols. A disagreement between two independent inferences does not diagnose whether an observed prefix was sufficient. We verify the prefix separately for each request.

An earlier series is preserved in `ledgers/repeat/historical.csv`. Its final single-prompt Source R mean was 4,071 ms. In the two repeat processes the corresponding values were 361 and 357 ms. The two largest dual-prompt rounds contributed 86.5% of the earlier Source R minus Source G mean difference. They contributed about 28.1% in each repeat. We keep the historical and repeat observations separate. See `tables/repeat-drift.csv` and `paper/claims.json`. The bootstrap in `tables/repeat-contrasts.csv` resamples paired rounds within sessions, seed 20261211.

## GradeSQL

The four policies ran on the same 1,534 OmniSQL lists in four passes. The acquisition used the native FP16 decoder. Each pass processed questions individually. We recorded 24,544 deliveries and 63,864 scores. Repeated scores for all 7,895 eligible inputs agree. The clock covers the stopping logic and scoring with tokenized inputs in memory. Table 6 reports score counts per pass and latencies pooled across passes. GradeSQL percentiles use the rank obtained by rounding the probability times the sample size up to an integer. The fraction explained by Entry is the R-to-Entry difference divided by the R-to-G difference for the same statistic. For p99 it compares separate quantiles, without matching the requests at those ranks.
