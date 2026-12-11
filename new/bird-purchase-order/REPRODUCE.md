# Numerical replay and fresh acquisition

These instructions reproduce the archived trigger-only comparison in §4.1 and Appendix A.2. For the full-panel source-order comparison see the [GradeSQL and accuracy replay](../../a100/quality/README.md). For offline review, only the first command block is needed.

The numerical replay requires Python 3.11+ and its standard library. From this directory run:

```sh
python3 assemble.py evidence replay
cmp evidence/summary.json replay/summary.json
```

The replay validates the complete frozen roster, capture and purchase catalog hashes, source/alternative orders, native winner and fidelity checks, full scores on the trigger union, structural zero differences elsewhere and every affordable winner on observed prefixes by independent binary-endpoint enumeration. It regenerates paired.json with a record for every arrival, summary.json with both endpoints and all sensitivities. Scores are original FP16-derived scalar values stored as ordinary exact Python float representations, with all tied zeros retained. Only marked costs can be summed as actual measured score counts. Unmeasured nontriggers contribute their known paired zero to the full denominator. Arrival IDs and candidate slots are zero-based. Conditioning and unconditional estimates weight arrivals by their real frequency in the complete finite release. Cluster resampling treats its 11 databases as the putative generalization units; it does not measure random variation in the census itself.

## Fresh capture and scoring

Use freeze_roster.py to fetch pinned source members and reconstruct the roster. Roster generation reads the question, evidence, source generation prompt and eight SQL texts. It uses no official annotated answer. stage_sources.py verifies each original database SHA-256 before preparing dbs.zip. An optional image directory can reuse byte-identical files. Run both in transient storage, allow enough room for the ZIP, decompressed and temporary materialized results, and compare the regenerated roster with the frozen roster.jsonl.

```sh
python3 freeze_roster.py work/cache work/roster.jsonl
cmp roster.jsonl work/roster.jsonl
python3 stage_sources.py work/cache work/dbs.zip
```

Stage capture.py, analyze.py, roster.jsonl, sources.json and the bundled [execution.py](../gradesql-7b/execution.py) beside dbs.zip on the assigned worker. GRADE_BASE points to a verified local copy of the OmniSQL-7B checkpoint pinned in ROSTER.md. Run `python capture.py --workers 2`. It independently materializes each distinct SQL, revalidates eligible guards, applies the native tokenizer, and writes capture.json, catalog.json, capture-stage.json and private purchases.json. A public seal of the three hashes preceded the first score. Matched materialized files are byte-compared before sharing a group. Timed-out SQLite executions and observed row order can vary with the host; only the sealed numeric inputs are expected to reproduce the released findings exactly.

For fresh model scoring copy score_worker.py, the sealed capture.json, capture-stage.json and private purchases.json, the original GradeSQL Spider adapter model and adapter_config.json under weights/adapter/, and the five helpers `loader.py`, `native_scalar.py`, `fidelity.py`, `screen.py` and `execution.py` from [the bundled GradeSQL directory](../gradesql-7b/) to an isolated working directory. Retrieve the native publisher source and name it publisher.py. Exact file hashes are verified by the worker. Run `python -u score_worker.py` with the same GRADE_BASE. The worker validates the source integrity, recompiles independent trigger membership, tests SHA-keyed seeds, uses token-exact keys from the capture and checks the first/last selected scalars via full publisher decoding. It verifies every native selected slot by applying the publisher ranker under the two limiting assignments for unscored lower tiers. The reusable score-attempts directory contains per-attempt receipts. Keep it and score-clock across a genuine interruption. Only numeric receipts may leave the private run namespace. A score-dependent extension of the cohort would require an entirely new study.

GPU-less numerical reviewers use the first two commands only. The full BIRD benchmark carries source-specific licenses. Original question text, sampled SQL, model weights, row values and database images are available from the original publishers under their terms; they are not included in this repository. [Publisher score and rank](https://github.com/sisinflab/GradeSQL/blob/9b59d6ca2f5944d22f6d375e097779163c99da21/src/test_time_scaling/test_time_scaling.py) · [Publisher prompt assembly](https://github.com/sisinflab/GradeSQL/blob/9b59d6ca2f5944d22f6d375e097779163c99da21/src/choose.py) · [OmniSQL-7B](https://huggingface.co/seeklhy/OmniSQL-7B/tree/af4eed67f561bbeea555c017dae4b38b93bac2eb) · [GradeSQL-Spider adapter](https://huggingface.co/sisinflab-ai/GradeSQL-7B-ORM-Spider/tree/dd120fed388875277e0a79d5061171ae438e28a3)
