# Independent CUDA timing extension for LEVER

Preserving the scorer's selected literal SQL cost **25.46 ms more per request** than preserving its complete result in this hot-cache measurement (95% paired database-cluster interval **14.47–41.45 ms**). The panel comprised 79 Spider development questions from 20 databases, disjoint from the earlier 20 timed questions. There were 944 fresh exhaustive forwards plus 654 service forwards, all on a single RTX 3070 Laptop GPU. All 316 deliveries met their assigned contract.

## Offline reviewer path

Use Python 3.10 or newer with assertions enabled. Supply a new or empty output directory. The reviewer script works from any working directory and uses only the Python standard library.

```sh
python3 /path/to/lever-cuda/review.py --output /path/to/empty-review-results
```

The script checks SHA-256 integrity, reconstructs the exclusion and hash-stratified sample, runs both stopping rules on their numerical inputs and verifies all 316 purchase paths and selected slots. It independently computes the fresh exhaustive argmax using binary32 addition and the native first-occurrence tie rule, checks every purchased value against its exhaustive value, and rechecks SQL or result fidelity. It then writes summary.json, report.json and review.json. Both recomputed summaries are compared to recorded expectations. Counts, identities and paths are exact. Floating-point summaries allow a relative tolerance of 1e-12 and an absolute tolerance of 1e-9 across Python versions.

| Quantity | Value |
|---|---:|
| Source slots / distinct token vectors per question, summed | 1,326 / 944 |
| Service forwards for G / R, 158 services per arm | 272 / 382 |
| G / R mean service time | 60.26 / 85.72 ms |
| Question-level paired median / p95 difference | 1.05 / 108.33 ms |
| Distinct purchase paths / identical purchase paths | 29 / 50 questions |
| G zero-score / positive-score early stops relative to R | 21 / 8 questions |
| G returned different SQL with matching full output | 8 questions |
| Absolute within-arm repeat difference, median / p95 | 0.33 / 15.05 ms |

Each new exhaustive value is independently purchased, outside the four service clocks. Each service starts from the prepared token vectors and prepaid complete result classes, a resident model, and an empty score cache. Per-arm times include plan construction, all synchronous purchases and delivery of the selected original SQL. Model/tokenizer startup was 1.379 seconds. Preparing the entire selected panel took 2.805 seconds, including 0.536 s for input rendering/tokenization and 2.245 s for SQL capture and classification. Fresh exhaustive scoring took 32.945 seconds. Historical mixed-batch winners are included solely for the 79-way winner-agreement diagnostic. The earlier MPS physical clock has a different machine and panel.

## Files and units

- `recorded/services.jsonl` contains one exhaustive record plus four service rows per question. A slot header contains SHA-256 identities for SQL, unpadded truncated T5 tokens and complete output, generator prior, status and row count. No SQL text, raw token vector or result row is shipped. The reference row contains slot-aligned positive log probabilities and the exhaustive time, question-local SQL construction time, number of unique SQLs and tokenization time. A service row contains contract, repetition position, selected slot and paid slot sequence, per-forward probabilities on the log scale and synchronous times. Its X field is zero because the full SQL cache was prepaid.
- `recorded/panel.json` fixes the 79 anonymous database/archival question indices and selection hashes. `recorded/environment.json` gives hardware, dependencies and setup timers. `recorded/summary.json` and `recorded/report.json` are the checked numerical results.
- `source/historical/` includes the numeric and hashed inputs required for independent reuse and archive-alignment checks. They contain original source index, database name, per-slot literal/prompt/token/output hashes, execution status and historical per-slot scores. No original prompt, question, SQL, database row or weight is redistributed.
- `scoring.py` contains the measured controller, including shared-token eligibility and first-index binary32 ties. `audit.py` implements the independent score, prefix, contract, bootstrap and repeat checks; `tables.py` computes per-database and disposition tables.

## Fresh physical measurement from original sources

On a user-authorized remote CUDA worker, obtain the following files directly from their original publishers under their access and use terms. Leave all SQL, model inputs, model outputs and database images on that machine.

1. Save the original LEVER verification ZIP (114,286,477 bytes) as `lever.zip`. The SHA-256 is `6ac87f614a49b2c5d295f74459b100491a6d59c98dc6d44e7a02a042a4fd8ae7`. [Author release instructions](https://github.com/niansong1996/lever#data) · [Author download](https://drive.google.com/file/d/1pxFSnQVZKTJ9uAeZWiMopMbP8pdWK7GI/view)
2. Save the original Yale Spider database archive (205,800,266 bytes) as `spider_data.zip`. Its SHA-256 is `00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b`. [Yale publisher](https://yale-lily.github.io/spider) · [Publisher download](https://drive.google.com/file/d/1403EGqzIDoHMdQF4c9Bkyl7dZLZ5Wt6J/view)
3. Obtain config.json, special_tokens_map.json, spiece.model, tokenizer_config.json and pytorch_model.bin directly from the author checkpoint. The model SHA-256 is `702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf`. [Fixed model release](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d) · [Native individual-candidate scoring implementation](https://github.com/niansong1996/lever/blob/8173b747e6e1351176fe8ae6e3885db1bc63ab04/finetuning/lightning_modules/models/seq2seq_verification_model.py#L224-L297)

The run used Windows, Python 3.12.10, SQLite 3.49.1, torch 2.6.0+cu124, transformers 4.57.6, pandas 3.1.1, sentencepiece 0.2.3, tokenizers 0.22.2, numpy 2.4.4 and protobuf 7.36.2. On the remote worker, the stage command verifies publisher archive and checkpoint hashes and extracts only the 20 registered images. The fresh runner rebuilds the selected prompts and truncated token vectors, executes question-local distinct SQLite statements, remeasures every exhaustive and service score and checks their delivery. All runtime helper code and historical alignment receipts are included in this directory.

```sh
python /path/to/lever-cuda/source/stage.py --lever-zip /downloads/lever.zip \
  --spider-zip /downloads/spider_data.zip --model-dir /downloads/model \
  --work /private/work-inputs
python /path/to/lever-cuda/source/measure.py --work /private/work-inputs \
  --output /private/fresh-clocks
python /path/to/lever-cuda/audit.py /private/fresh-clocks
```

Fresh timings are new observations. The two-second SQLite cap can change the classification of a slow statement on another host. The runner records such differences against historical fingerprints. The two class-comparison privileges remain identical on each fresh measured panel. Historical cached log probabilities provide no paid values to the newly executed contracts.

## Twenty-question clean source check

The post-study reconstruction in `rebuild/` uses one of the 79 questions per database. Its recorded aggregate receipt compares the 245 freshly reacquired reference scores and 216 paid scores to the original 3070 service. These 20 questions remain part of the 79. To repeat this optional check on a CUDA host, use a fresh working directory. Copy the files in `rebuild/` to its root. Put the outer archive at `reviewer-rebuild.zip`, extract it under `reviewer/`, and run its main review entry with the output directory `numerical/` at the work root. Follow the source staging command above with `--work private-inputs` at the same root. Then run `python reproduce_subset.py` followed by `python compare.py`. The latter replaces the copied receipt with the new measurements. A different release ZIP changes the package hash printed in the receipt.
