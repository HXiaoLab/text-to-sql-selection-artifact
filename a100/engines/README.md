# Co-located native engines on A100

Run from the artifact root with Python 3.11 or newer and NumPy.

```sh
python3 a100/engines/replay.py --output native-summary.json
```

This offline reconstruction covers the four PostgreSQL and DuckDB cells in §5.2, Figure 5(a), the native-engine table and Appendix A.2. It checks all 2,784 deliveries against exhaustive engine-local winners. It reuses recorded wall clocks. It does not run a database or require a GPU.

## Measurements

The timed server used NVIDIA A100 PCIe 80 GB, singleton FP32 LEVER scoring, PostgreSQL 16.2 over a local Unix socket and embedded DuckDB 2.0.1. Original tables were imported before timing. Each question ran twice per engine with the three policy orders reversed on the second pass. Service time includes SQL execution, fetching and hashing, verifier calls and policy overhead. The reference sweep, loading, translation, connections and warmup are outside the service clock.

* Sys-BIRD uses 132 five-slot pools across 11 databases. Sys-Spider uses 1,870 archived slots across 100 questions and 19 databases. Stored Spider pool lengths vary up to 47 slots. These pools differ from the fixed draw counts in the live generation experiment.
* Zero reads no SQL and certifies the exact text. S buys at most two matched reads. U acquires all missing eligible results upfront. Failed or opaque results permit exact-text fallback only. The replay reconstructs each exhaustive winner from float32 joint scores with source-order ties and checks the delivered slot against the recorded result classes for that pass.
* For U minus S the observed means were +48.80 and −4.36 ms on BIRD, then +4.63 and +6.51 ms on Spider, in PostgreSQL and DuckDB order. Intervals resample whole databases with replacement, retaining paired observations and weighting by question count. Native contrasts use 50,000 draws with seed 20261210. Routing uses the original 10,000 draws with seed 20261204. Each comparison restarts NumPy's default generator.
* Unit acquisition cost divides U acquisition time by actual executions. Unit verification cost divides Zero score time by calls. The cost per saved score divides the U minus S acquisition difference by the S minus U score count. The output keeps both acquisition and SQL-fetch durations for the second candidate on BIRD Q639.
* One PostgreSQL BIRD question had a reference class change across passes and one read differed from the contemporaneous reference. Both observations remain in the ledger. Neither caused a contract mismatch.

## Routing and data

`features.json` holds the seven pre-timing numeric covariates from the frozen Spider pools. In order they are slot count / 30, distinct SQL count / 24, distinct verifier input count / 24, largest preview share, mean input token count / 512, fraction of distinct SQLs containing a join or set operator, and fraction containing grouping or DISTINCT. The replay checks the first three against each A100 pool. For each test question it excludes that database and takes the 12 closest pools by squared Euclidean distance, breaking ties by question ID. Neighbor purchase counts and unit prices predict a policy. Equal overhead cancels in that comparison. The known-count diagnostic uses held-out purchases only after the fact. Regret is excess mean time over the fastest policy on that question.

`ledger.json.gz` contains only numeric traces, public benchmark identifiers and policy labels. Text and verifier keys identify the first equivalent slot in each pool. Result IDs are local to each question and engine, shared across its two passes. Null denotes an ineligible result. Read arrays contain slot index, execution flag, acquisition ns, SQL-fetch ns, hashing ns and reference match. Score arrays contain the first equivalent input slot, log probability, elapsed ns and forward ns. All slot indices start at zero.

`extract.py` documents the projection from the original A100 return and verifies each consumed native block against its stage receipt. An authorized holder can run `python3 a100/engines/extract.py full-results.zip --output new-ledger.json.gz` and compare the decompressed JSON. The original archive SHA-256 is `4b9de14e04a917482973ebdfc3b0eddc638dee2761dc36e32ab62037e410e0e8`. The public replay reads only the included projection and features.
