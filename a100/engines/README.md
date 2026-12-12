# PostgreSQL and DuckDB with LEVER

Run from the artifact root with a fresh output path.

```sh
python3 a100/engines/replay.py --output results/a100/engines.json
```

The panel contains 132 five-draw BIRD questions across 11 databases and 100 Spider questions with 1,870 candidate slots across 19 databases. Each question ran twice on each engine under three policies, with the order reversed on the second pass. The replay checks all 2,784 deliveries.

The measurements used singleton FP32 LEVER scoring, PostgreSQL 16.2 over a local Unix socket and embedded DuckDB 2.0.1. The service clock covers execution, fetching, hashing, verifier scores and policy overhead. Data import, translation, connections, warmup and the Full reference sweep precede the timed runs.

- `Zero` is Preview only. It reads no additional results and certifies R.
- `S` is Capped. It executes up to two candidates with matching previews.
- `U` is Eager. It retrieves all missing eligible results at entry.

Failed or opaque results require an exact SQL match. The replay rebuilds each Full winner with float32 joint scores and source-order ties. One PostgreSQL BIRD reference class changed between passes and one read differed from its contemporaneous reference. Both remain in the ledger. All delivered candidates satisfy their contracts.

Each cell contains `policies` and `contrasts`. Positive `U-S` means Eager took longer than Capped. The paired 95% intervals use 50,000 whole-database draws with replacement and question weighting, restarting NumPy's default generator with seed 20261210. Unit acquisition time divides Eager acquisition time by executions. Unit verification time divides Preview only scoring time by verifier scores.

[ledger.json.gz](ledger.json.gz) stores zero-based slot indices and question-local result labels. Read records give the slot, execution flag, acquisition, fetch and hashing durations in nanoseconds and a reference-match flag. Score records give the first equivalent input slot, log probability, elapsed time and forward time in nanoseconds. The optional [extract.py](extract.py) verifies the original recorder receipts and creates this projection.
