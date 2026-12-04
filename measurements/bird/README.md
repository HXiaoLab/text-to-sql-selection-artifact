# BIRD-132 native engines and pairwise judge

From the artifact root, use Python 3.10 or later to rebuild the BIRD native latency table, execution and score prices, successful-read tails, pairwise tournament bills, and their database-cluster intervals. This offline command uses the standard library and four numerical input files.

```sh
python3 measurements/bird/review.py --output bird-results
```

Both studies use 12 questions from each of the 11 BIRD development databases. Within each database, the 12 smallest SHA-256 values of `bird-native-v1|{db}|{question_id}` among the 500 Mini-Dev questions determine inclusion. DPC supplied five draws per question. The 660 draws contain 605 distinct within-question SQL texts. Database indices 0–10 follow alphabetical order of the original database names. Question IDs match the benchmark. Candidate IDs follow first appearance within a question.

## Native service

Each of the 132 questions received two visits per policy and engine. PostgreSQL 14.20 over loopback TCP, embedded DuckDB 2.0.1, the selector and the FP32 LEVER verifier ran on one RTX 3070 Laptop GPU workstation. The services began with the same original SQLite previews. The R policy certifies the exhaustive winner's text using only scores. S can purchase up to two native reads when viable candidates have matching previews. U requests all distinct texts up front. S and U certify the exhaustive winner's complete ordered, typed result on that engine. Opaque outputs only match the same text.

| Engine | R mean ms | S mean ms | U mean ms | U − S ms [95%] | Extra executions / scores saved | Extra acquisition ms per score saved | Measured score price ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| PostgreSQL | 164.81 | 161.09 | 196.08 | +34.99 [−2.70, +75.83] | 1,098 / 138 | 104.64 | 39.51 |
| DuckDB | 163.88 | 158.01 | 148.58 | −9.43 [−20.93, +0.86] | 1,098 / 152 | 21.62 | 39.29 |

All 1,584 visits satisfied their engine-local contract. Database and verifier timing includes the actual read or score calls on each path, including paid failures. The visit clocks start after candidate generation, preview preparation, SQL translation, database import, model startup and reference collection. For the slow-read count, average each statement's two successful U executions with complete fetching before applying thresholds. On PostgreSQL, 113 of 392 exceeded 20 ms and 11 exceeded 100 ms. On DuckDB the counts were 5 and 1 of 406. These thresholds exclude result hashing.

## Pairwise judge

Qwen2.5-Coder-7B-Instruct, quantized Q4_K_M and served by llama.cpp b8088, chose between two SQL candidates in a fixed A/B orientation. All 1,129 unordered pairs received one physical singleton judgment. The judge saw question, evidence, schema and SQL. The replay starts from a complete cache of result-equivalence labels. It finds the first comparison prefix at which all possible champions share one result (G) or identify one SQL text (R). Knockout keeps the surviving incumbent and the unread challengers. Copeland enumerates completions of the unread matches, with ties resolved by source order.

| Tournament using original SQLite labels | G calls | R calls | R − G | Affected / 132 | Mean R − G serial ms per question [95%] |
|---|---:|---:|---:|---:|---:|
| Knockout, source order | 355 | 473 | 118 | 45 | 283.71 [199.07, 368.99] |
| Knockout, decreasing draw frequency | 354 | 473 | 119 | 46 | 287.75 [201.62, 375.37] |
| Copeland, source order | 663 | 884 | 221 | 49 | 532.71 [369.98, 688.48] |
| Copeland, cross-group first | 604 | 916 | 312 | 63 | 781.15 [542.74, 1,043.94] |

Each policy sums the physical durations of its purchased judge calls. These serial replay times exclude candidate generation, result-cache construction, application execution and whole-policy overhead. The fixed A/B orientation produced 818 A choices and 311 B choices, with 143 cycles among 1,065 triples. The control that admits only the first candidate in each result group changes the exhaustive selector. Its G and R paths coincide for all four orders. Secondary analyses reuse the same physical judgments with PostgreSQL and DuckDB labels. All comparisons measure reproduction of the exhaustive selector on the specified snapshot. The package has no gold correctness labels for this experiment.

## Included evidence and outputs

| Input | Contents |
|---|---|
| `pools.jsonl.gz` | One record per question with the ordered draw IDs and its distinct candidates. Each candidate has a log frequency prior, exhaustive verifier log score, preview class or null, a static guard flag, first representative index for each engine, and a success flag. Complete native equivalence required both reference passes to succeed and agree. Within these pools the distinct verifier inputs and distinct texts correspond one-to-one. |
| `visits.jsonl.gz` | One measured native visit per question, engine, repetition and policy. Each includes its returned candidate and total wall time, ordered reads with billed execution, success, SQL/fetch, hashing and acquisition clocks, and ordered scores with candidate, observed log score, scorer call and device-forward clocks. Input clocks are in nanoseconds. |
| `pairs.csv.gz` | One physical judge call per question and unordered pair. Columns identify the two candidates, the candidate presented as A, the winning candidate and the singleton wall time in nanoseconds. |
| `bootstrap.bin.gz` | 10,000 samples of 11 database indices, one unsigned byte per draw in row-major order. These are the draws from NumPy `default_rng(20261204).integers(11, size=(10000, 11))`. Each selected database contributes all 12 questions. |

The program reconstructs native purchases from the revealed scores and read results and checks the delivered candidate against the exhaustive score oracle. `native_requests.csv` exposes every visit's counts and clocks. `native_cells.csv` contains the six policy-by-engine totals and latency percentiles. `native_prices.csv` reports the U − S contrast and two unit prices. The SQL price divides total U acquisition time by its paid executions. The score price divides total R scorer-call time by its paid scores. `native_successful_reads.csv` contains each twice-successful statement with both physical clocks.

`pairwise_paths.csv` contains 3,168 per-question comparisons (132 questions × three result interfaces × two contestant sets × four orders), including the exhaustive winner, both delivered candidates, paid counts and total nanoseconds. `pairwise_results.csv` reports the 24 aggregate rows. `summary.json` includes panel, call, cycle and slow-read counts. Native interval estimates first average the two visits per question. Both studies retain pairing within database and use linearly interpolated 2.5th and 97.5th bootstrap percentiles.

## Sources and reuse

- BIRD by Li et al. supplies the roster, question/evidence and Full Dev database images for the June 2024 release (archive SHA-256 `cdd6d19faeb45a23970b98d3ef6c40a87987c95459c2cf12076897a60cf5a630`). The BIRD team announced CC BY-SA 4.0 for its benchmark data. [BIRD source and terms](https://bird-bench.github.io/) · [Pinned Mini-Dev annotation release](https://huggingface.co/datasets/birdsql/bird_mini_dev/tree/5b256b5a9c17478f06ed6912612e9a14d17065c8/archive/bird_mini_dev_2025-07-04/data)
- HKUSTDial's five DPC draws use Qwen2.5-Coder-7B-Instruct. The pinned BIRD candidates file has SHA-256 `b45fd3525346437c8a8fef4cb094c607ec85b6b93d26f9631c09f4b3a4e29f7c`. The repository's software is MIT licensed. [DPC candidate release](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_BIRD_Mini_Dev.json) · [DPC license](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/LICENSE)
- The native scorer uses Ni et al.'s LEVER Spider-Codex checkpoint, weight SHA-256 `702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf`. The judge uses Qwen's official GGUF, SHA-256 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`. Source text, database images and model weights remain available under the respective upstream terms. This module distributes numerical observations and decision code. [LEVER model](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d) · [Qwen model](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a) · [llama.cpp build](https://github.com/ggml-org/llama.cpp/releases/tag/b8088) · [Artifact license](../../LICENSE.md)
