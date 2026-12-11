# Frozen one-direction reference and earlier A100 controls

For the primary repeated timing and stability experiment, use [judges](../judges/README.md). The input in this directory establishes the earlier one-direction reference for the same 132 BIRD pools. The complete replay checks the single-direction Copeland counts against both implementations and uses the knockout counts for Table 2.

```sh
python3 a100/pairwise/replay.py --output pairwise.json
```

Run beside the root `run.py` using a new output path. Each model's `canonical.bills` includes source and frequency knockout and both Copeland schedules with SQLite labels. The 32B source-order knockout costs 357 calls for rows and 473 for text. One representative per group changes the full tournament. The diagnostic also holds the decisions fixed while changing result labels to PostgreSQL or DuckDB.

The `online` branch is an earlier **two-pass control** varying concurrency and prefix caching. Its 150 blocks and 19,800 deliveries do not enter Tables 5 or 9 or Figures 4 and 5. It used BF16 Qwen2.5-Coder-Instruct with vLLM 0.11.1 on an A100 PCIe 80 GB. For the control, the 10,000 database draws use Python Random seed 20261210. The repeated primary experiment has its own paired-round and database estimators.

The compressed ledger contains hashed text identities, local result classes, multiplicities, measured pair winners and numeric control traces. For authorized holders of the original materials, `extract.py RUNNER RETURNS OUTPUT.gz` verifies the input block hashes and produces this projection. No model, raw inputs or original archives are needed to run the numerical review.
