# WAN service, voting order and approximate stopping

From the root, use Python 3.11+ and NumPy with a fresh output directory.

```sh
python3 measurements/systems/review.py --output systems-results
```

The offline check reconstructs 11 reports, compares them with `expected.zip` and checks both per-question decision digests. The remote SQLite panel used a local Apple M3 Pro MPS verifier. The linked [A100 modules](../../a100/README.md) cover the separate co-located database engines, GPU batching and vLLM serving. Their clocks are analyzed separately.

| Measurement | Inputs and reconstruction | Main outputs under the chosen directory |
|---|---|---|
| §5.4, Table 8. WAN reads | 100 Spider questions in 19 databases, five policies, one or eight concurrent clients and five full visits per cell. Recompute 5,000 request clocks, check the delivered slot and every purchased capture against the remote reference, and count physical executions, forwards and RPCs. For each load, contrast the bundled two-read cap (`SB`) with bundled full fetch (`UB`). | `wan/pooled.json` contains all service cells, paired time-round intervals and completions per total block elapsed time. `wan/cluster/paired.csv` gives the database-mix intervals. `wan/component/selector.csv` partitions the clocks of the original requests. |
| §4.1, Table 3. First candidate, then frequency | Reuse the artifact's voting tapes and certificate implementations. Replay frequency, first-then-frequency and source order on all twelve panels. The entire 54,441-row per-question file is checked against its archived digest. A separate check also matches 37,215 bills to earlier public ledgers. The panels reuse questions and candidates. | `schedules/vote-summary.csv` contains all 36 panel/order rows, clustered intervals and G/R cost changes. `schedules/vote-questions.csv.gz` includes the chosen slots, first candidate's outcome and every execution count. |
| §6.3. Approximate stopping | Replay the bounded-LEVER score prefixes for 1,032 Spider and 500 Transfer-500 requests. Refit the top-k and score-margin rules at 1% and 5% separately for each contract, using only other databases' data. An independent implementation checks all 15,320 decisions and 248 held-out choices. Gold execution accuracy has 499 eligible Transfer-500 questions. | `schedules/approx-summary.csv` gives saved scores, changed results, changed texts, gold repairs and newly wrong answers. `schedules/approx-folds.csv` retains training counts and the chosen parameter. `schedules/approx-questions.csv.gz` retains every held-out decision. |

The [voting order table](vote-order.csv) is the release copy of `schedules/vote-summary.csv`. The full driver checks them against one another. For approximate stopping, the gold labels measure execution agreement with the benchmark answer. Certification compares the delivered text or result with a particular exhaustive selector.

WAN policies use Zero for no reads (recorded as R), S for at most two additional reads and U for upfront acquisition. SB and UB bundle the respective reads into one RPC per question when a read is necessary. A separate two-visit instrumentation run breaks down execution, fetching, encoding and transport in `wan/component/instrumented-acquisition.csv`.

For throughput, each makespan covers a whole concurrent block. The paired-round bootstrap samples five full rounds with replacement. The database bootstrap samples 19 databases, retaining all questions and repetitions in a sampled database. At eight clients SB minus UB averaged +120.44 ms with a round interval of [95.89, 158.03] and a database interval of [−12.36, 334.84]. Quantile components interpolate the two requests bracketing the quantile of total latency.
