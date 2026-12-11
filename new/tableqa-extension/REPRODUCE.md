# Reproduce the TableQA extension

This module replays the archived TableQA generator pools used in Appendix A.2. Its optional CUDA procedure reconstructs the original samples independently of the paper’s A100 service measurements.

**Offline.** With Python 3.10+ and assertions enabled, run the portable directory's review.py from any working directory. It checks the payload manifest, reconstructs the 4,080-question frame and both hash rosters, replays two purchase-key rules, three endpoints and both cold orders, verifies per-question winning votes and purchases, and reconstructs the reported table-cluster intervals and repeat hashes.

```sh
python /path/to/tableqa-extension/review.py --output /path/to/empty-result-folder
```

**Source reconstruction on an authorized CUDA worker.** Download TableQA's publisher test questions, table metadata and SQLite image; obtain the two historically aligned submission files from their original sources. The included sources.py performs the five downloads under fixed revisions. Their digests are in expected-source-hashes.json. Keep these original bytes and model inputs/outputs in a private workspace. No original natural-language question, SQL, completion or raw table cell is redistributed. The corpus has academic-use and redistribution restrictions. [TableQA publisher](https://github.com/ZhuiyiTechnology/TableQA/tree/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c) · [Ted469](https://github.com/Ted469/Games_NL2SQL/tree/5c5c26af995f1f09aa00bd8d339eb4031b91a0ea) · [Yangj96](https://github.com/yangj96/nl2sql/tree/2cb0a38f56bee44d207072136a9f1c31419ece83)

Fetch BF16 model.safetensors, tokenizer.json, tokenizer_config.json, chat_template.jinja, config.json, generation_config.json and processor configs directly from the fixed Flash-SQLite checkpoint into WORK/model. The runner verifies the 4,426,558,864-byte model's SHA-256. The public publisher checkpoint and the complete software versions identify the scorer. The measured Windows CUDA dependency set includes Python 3.12.10, torch 2.6.0+cu124, transformers 5.4.0, tokenizers 0.22.2, sqlglot 30.31.0 and SQLite 3.49.1. CUDA uses BF16, eight categorical batch rows, unit temperature, top-k 20 then top-p .95, a maximum of 224 new tokens and the last complete SQL fence. Each question's fixed 32-bit seed is recorded. The historical comparator used MLX 0.32.5, mlx-lm 0.32.2 and transformers 5.24.1. Different pseudorandom generators and hardware can produce different texts. [Pinned author checkpoint](https://huggingface.co/AlioLeuchtmann/flash-sqlite/tree/1d4e636366ad30d0fe5bc68027ccbf6e59b51aba)

Set CODE to the portable package directory and WORK to a fresh private directory. In a shell supporting these variables, run the following commands on the CUDA worker. Paths may also be passed literally under Windows.

```sh
python "$CODE/sources.py" "$WORK"
python "$CODE/intake.py" "$WORK"
python "$CODE/expand.py" "$WORK"
python "$CODE/generate.py" "$WORK"
python "$CODE/generate.py" "$WORK/confirmation" --n 64 --model-dir "$WORK/model"
python "$CODE/compare_generation.py" --work "$WORK" --output "$WORK/released-hash-comparison.json"
python "$CODE/bridge_inputs.py" "$WORK"
python "$CODE/repeat_three.py" "$WORK"
python "$CODE/generate.py" "$WORK/repeat-three" --n 3 --model-dir "$WORK/model"
python "$CODE/repeat_three.py" "$WORK" --compare
python "$CODE/capture.py" "$WORK"
python "$CODE/capture.py" "$WORK/confirmation" --n 64 --db "$WORK/sources/db"
cp "$CODE/old-32.jsonl" "$WORK/old-32.jsonl"
python "$CODE/analyze.py" "$WORK"
python "$CODE/check.py" "$WORK"
```

The full-release comparison matches every fresh source ID and input identity to the published 96- and 64-question seals, then compares each of the eight completion SHA-256 values and each of the eight extracted-SQL SHA-256 values. It expects 1,280 matches of each type. The JSON report lists every changed digest by cohort, source ID, zero-based slot and hash type, plus missing or unexpected questions. A full match exits 0, observed differences exit 1 and an unreadable or malformed seal exits 2. A new device or sampling implementation can yield a different pool. The separate three-question repeat assesses same-run repeatability across processes.

The native projection records actual SQLite outcomes using a read-only connection, a 10-second per-statement execution budget, full rows and a width-aware complete-result key. The historical native contract treats a blank's SQLite zero-column cursor as an execution success. The strict endpoint drops failed, visibly missing or zero-width statements, preserves successful empty-row relations with a positive column count, and separately prices attempted versus freely rejected visible blanks. Exact SQL and the shared, bounded SQLite-token whitelist (case, quotes and operators preserved; whitespace/comment spans ignored when fully tokenizable) use the same permissions for G and R. Store actual raw completions and rows only on the worker; retrieve or publish hash/numeric projections after validation.

The fresh tape represents what a request would learn from each purchased SQL. The policy opens only purchased observations and backs both contracts with the same static upper bounds. Output includes per-stage and combined CUDA estimates plus the separate earlier MLX panel. Each new question represents one sampled distinct content cluster. For merged inference, 10,000 deterministic bootstrap draws resample whole clusters inside collection stage and original table-size stratum. The exact two-sided binomial bounds for the frequency of a nonzero premium approximate a common Bernoulli probability across strata; one Chinese competition cannot establish cross-source generality. Counts estimate execution work on these candidate pools, outside gold-answer accuracy evaluation. Newly generated time is included in the recorded environments and seals without interpreting it as a deployment latency comparison.
