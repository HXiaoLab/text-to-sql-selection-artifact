# Running the experiments

Use these scripts to collect new judgments, measure latency on your hardware or run the SQL on other databases. To rebuild the paper's tables and figures from the recorded runs, start with the [CPU replay](../README.md#reproduce-the-results).

| Paper | Instructions | What the scripts record |
| --- | --- | --- |
| §2, Table 1 | [BIRD inputs](#bird-inputs), [OmniSQL](#omnisql-judges), [DPC](#dpc-judges) | Result groups, reference matches and pairwise judgments |
| Figure 1, Table 1 | [GradeSQL and LEVER](#verifiers) | Verifier scores and selected statements |
| Figures 4–5 | [OmniSQL](#omnisql-judges) | Figure 4 reuses the same judgments for each weight. Figure 5 uses a worked example. |
| Figures 6–7 | [Timed requests](#timed-requests) | Per-request traces, including the row and SQL stops |
| Figure 8 and Table 2 | [Changed databases](#changed-databases) | Executions of the preview, final SQL and reference |

The scripts keep the question IDs and candidate order from the [recorded runs](../data/README.md). Timing on existing candidates uses the recorded result groups. The BIRD tests in §6 use the same pairs of statements as the paper. New measurements go into a separate directory. Latency depends on the hardware, and a close model decision can change between runs.

## Setup

Start in the directory containing `run.py`. The commands below put the [source data](../LICENSE.md), model weights, SQL previews and outputs under `$W`. For a long run, replace `$(mktemp -d)` with a persistent directory outside the repository. Keep the same paths when you resume.

```sh
umask 077
ROOT="$PWD"
A="$ROOT/acquisition"
W="$(mktemp -d)"
echo "$W"
S="$W/source"
B="$W/inputs"
M="$W/models"
O="$W/observations"
mkdir -p "$S" "$B" "$M" "$O"
python3.12 -m venv "$W/judge"
PY="$W/judge/bin/python"
"$PY" -m pip install -r "$A/requirements.txt"
"$PY" -c 'import sqlite3; print(sqlite3.sqlite_version)'
```

For CPU input preparation, Python 3.12 with `numpy==2.3.5` and `tokenizers==0.21.4` is sufficient. Run Python with assertions enabled. We checked the inputs with SQLite 3.55.0. Other versions may differ in the syntax they accept or the order in which they return rows.

The GPU commands assume Linux, CUDA and one GPU with BF16 support unless a section specifies otherwise. Keep only the models you need in the loop below. The downloader uses `curl` and verifies each file against the revisions, sizes and checksums in [models.json](models.json).

```sh
for k in q7 q14 p14 g9 q32 phi; do
  "$PY" "$A/fetch_weights.py" "$k" "$M/$k"
done
```

## BIRD inputs

Place the files in `$S` using the names below. [pins.json](pins.json) lists checksums and download URLs where available.

| Local name | Source |
| --- | --- |
| `official-dev.zip` | [BIRD Dev](https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip). The preparer extracts `dev.json` and `db/<name>.sqlite`. An existing extracted copy with the same hashes also works. |
| `annotations.json` | [BIRD Mini-Dev SQLite questions](https://huggingface.co/datasets/birdsql/bird_mini_dev/resolve/5b256b5a9c17478f06ed6912612e9a14d17065c8/archive/bird_mini_dev_2025-07-04/data/mini_dev_sqlite-00000-of-00001.json) |
| `candidates.json` | [DPC, five draws](https://raw.githubusercontent.com/HKUSTDial/DPC/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_BIRD_Mini_Dev.json) |
| `preds.json` | `OmniSQL_eval_results/OmniSQL-7B_dev_bird/sampling_.json` in the [OmniSQL prediction release](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results/README.md) |
| `mini-db/<name>.sqlite` | For the DPC execution check, extract each `<name>/<name>.sqlite` from the database directory of [Mini-Dev](https://bird-bench.oss-cn-beijing.aliyuncs.com/minidev.zip). Five of the eleven files differ from Dev. |
| `picker.csv` | For execution prompts and fitting, use `binary_query_picker_training_dataset_all_pairs.csv` from [the picker data](https://huggingface.co/datasets/MrezaPRZ/picker_extended_dataset/tree/50f673747010a17244b96c990d5eb1f581811b1c). |
| `train.jsonl` | For fitting, use `train-00000-of-00001.jsonl` from [filtered BIRD training questions](https://huggingface.co/datasets/birdsql/bird23-train-filtered/tree/4068469807b255fcfc0816bdd520946fe460d256). |
| `tokenizer.json` | For `--grade` only, use the [OmniSQL tokenizer](https://huggingface.co/seeklhy/OmniSQL-7B/resolve/af4eed67f561bbeea555c017dae4b38b93bac2eb/tokenizer.json). |

### Check execution results

Run `prepare.py` once. Omit `--grade` if you are skipping GradeSQL. The two `eligibility.py` commands execute the candidates and reference queries and report differences in result groups or execution accuracy (EX) by question. To check one database, append `--database california_schools` to either command.

```sh
"$PY" "$A/prepare.py" "$S" "$B" --grade
"$PY" "$A/eligibility.py" "$S" "$O/labels" DPC
"$PY" "$A/eligibility.py" "$S" "$O/labels" OmniSQL
```

For DPC we use the Mini-Dev question and the schema from the original Dev prompt. We run both the candidates and the reference on Mini-Dev. Of the 500 questions, 132 are reserved for the repeatability check. OmniSQL uses Dev throughout. Question 701 has no scorable reference in either collection.

Each candidate has a 30-second timeout. The Dev check compares the full result in row order and preserves cell types. The Mini-Dev check also limits a result to 200,000 rows. Both checks write to `$O/labels`. Add `--require-match` to return a nonzero exit code on a mismatch.

Eight OmniSQL candidates timed out in the original run. A faster machine may finish one of them. For instance, candidate 6 on question 596 finished on a second run and still failed to match the reference. We keep the original candidate set for replay and prompt preparation because the judges never saw the timed-out candidates.

### Prepare the OmniSQL prompts

For each successful candidate, `prepare_picker.py` reads sample rows and checks the result group against the archive. It allows 60 seconds per query and fixes the clock for time-dependent SQL. Add `--reuse` to use a previous capture. The second command verifies the checksum of all 42,014 prompts, including both orders of each pair.

```sh
"$PY" "$A/prepare_picker.py" "$S" "$B/omni.json.gz" "$A/pins.json" \
  --capture "$B/previews.json.gz" --template "$S/picker.csv" \
  --output "$B/pairs.jsonl" --workers 2
"$PY" "$A/prepare.py" "$S" "$B" --pairs "$B/pairs.jsonl"
```

## OmniSQL judges

Tokenize the prompts for Qwen and Gemma, then train three adapters on the same Qwen 7B base. The training set contains 4,227 pairs. The 609 validation pairs come from separate databases.

```sh
ARCH="$ROOT/data/selection/bird.jsonl.gz"
"$PY" "$A/pack_qwen.py" "$B/pairs.jsonl" "$ARCH" "$M/q7/tokenizer.json" \
  "$S/picker.csv" "$S/train.jsonl" "$B"
"$PY" "$A/pack_original.py" "$ROOT" "$S" "$B/pairs.jsonl" \
  "$M/q14/tokenizer.json" "$B/original.npz"
"$PY" "$A/pack.py" "$B/pairs.jsonl" "$M/g9/tokenizer.json" "$ARCH" "$B/inputs.npz"
for seed in 20261219 33817 79343; do
  "$PY" "$A/train.py" "$M/q7" "$B/fit.npz" "$O/fit-$seed" --seed "$seed"
done
```

Keep each selected checkpoint in its training directory alongside `done.json`. The timing and Spider experiments use seed `20261219`. To resume training or inference, rerun the command with the same inputs and output directory.

The functions below read the model revisions from `models.json`. To check the batch plan on CPU, define both functions and run `score_qwen q7 qwen plan-check --check`.

```sh
model_revision() {
  "$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))[sys.argv[2]]["revision"])' "$A/models.json" "$1"
}
score_qwen() {
  model_key="$1"
  pack_name="$2"
  run_name="$3"
  shift 3
  "$PY" "$A/infer.py" "$M/$model_key" "$B/$pack_name.npz" "$O/$run_name" \
    --kind qwen --revision "$(model_revision "$model_key")" \
    --max-tokens 16384 --max-attention 24000000 "$@"
}
score_qwen q7 qwen q7
score_qwen q14 qwen q14
score_qwen p14 qwen p14
score_qwen q14 original original
score_qwen q7 qwen lora --adapter "$O/fit-20261219/selected"
score_qwen q7 qwen s33817 --adapter "$O/fit-33817/selected"
score_qwen q7 qwen s79343 --adapter "$O/fit-79343/selected"
"$PY" "$A/infer.py" "$M/g9" "$B/inputs.npz" "$O/g9" \
  --kind g9 --revision "$(model_revision g9)"
"$PY" "$A/points.py" "$O" "$O/points"
```

After inference, `points.py` reads the eight `predictions.csv` files. For each judge it reports how many of the 1,528 eligible lists differ from the published scores. Choose a new output directory if you run this conversion again.

## DPC judges

We ran the DPC judges on an A100 using a local vLLM server. You can check the inputs before starting the server. Install vLLM in its own environment.

```sh
"$PY" "$A/dpc.py" "$B/dpc-prompts.jsonl.gz" q14 "$M/q14" "$O/dpc/q14" --check-only
python3.12 -m venv "$W/serve"
VP="$W/serve/bin/python"
"$VP" -m pip install vllm==0.11.1 torch==2.9.0 transformers==4.57.6 tokenizers==0.22.2
```

Start the server in one terminal. Once it is ready, run the client in a second terminal with the same paths and model key. The example uses `q14`. Repeat for `q7`, `phi` and `q32`, restarting the server for each model.

```sh
k=q14
VLLM_USE_V1=1 VLLM_NO_USAGE_STATS=1 "$VP" -m vllm.entrypoints.openai.api_server \
  --model "$M/$k" --served-model-name bird-local-judge \
  --host 127.0.0.1 --port 8000 --dtype bfloat16 --tensor-parallel-size 1 \
  --seed 20261204 --gpu-memory-utilization 0.90 --max-model-len 8192 \
  --max-num-seqs 64 --generation-config vllm --enable-prefix-caching \
  --disable-uvicorn-access-log
```

```sh
k=q14
"$VP" "$A/dpc.py" "$B/dpc-prompts.jsonl.gz" "$k" "$M/$k" "$O/dpc/$k"
```

The client sends 4,138 distinct pairs in both prompt orders across 500 questions. It saves each completed question and skips it on restart. The file `points.json` contains scores for the 343 eligible lists in the main comparison.

For the repeatability check, start a fresh `q14` server for each session. After warmup, the client runs exhaustive selection eight times on the 132 held-out questions, with up to eight clients at once. Each CSV records the selected statement index.

```sh
"$VP" "$A/dpc.py" "$B/dpc-prompts.jsonl.gz" q14 "$M/q14" "$O/repeat" --session 1
# Restart the q14 server here.
"$VP" "$A/dpc.py" "$B/dpc-prompts.jsonl.gz" q14 "$M/q14" "$O/repeat" --session 2
```

## Verifiers

GradeSQL and LEVER handle failures, empty results and repeated inputs differently. The [data guide](../data/README.md#which-statements-can-win) gives the candidate set each verifier uses at both stops.

### GradeSQL

Run `prepare.py --grade` as shown [above](#check-execution-results) to create `grade.json.gz`. Place the [base model](https://huggingface.co/seeklhy/OmniSQL-7B/tree/af4eed67f561bbeea555c017dae4b38b93bac2eb) in `$M/grade` and the [adapter](https://huggingface.co/sisinflab-ai/GradeSQL-7B-ORM-Spider/tree/dd120fed388875277e0a79d5061171ae438e28a3) in `$M/grade-adapter`. Keep `model.safetensors`, the configuration and the tokenizer together. The input check runs on CPU. The timing run loads the full model on one GPU.

```sh
"$PY" "$A/grade/collect.py" "$B/grade.json.gz" "$O/grade" --check-only
python3.12 -m venv "$W/grade"
GP="$W/grade/bin/python"
"$GP" -m pip install -r "$A/grade/requirements.txt"
"$GP" "$A/grade/collect.py" "$B/grade.json.gz" "$O/grade" \
  --base "$M/grade" --adapter "$M/grade-adapter"
```

Across four passes the script rotates the order of exhaustive scoring, the SQL stop, the initial check and the row stop. It writes `$O/grade/grade.jsonl.gz` and checks completed blocks on restart. Table 1 uses the first pass for call counts. The timing results use all four.

### LEVER

The Spider questions and databases come from [Spider](https://yale-lily.github.io/spider). The candidate SQL statements and their generation probabilities come from [Ni et al.'s LEVER release](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data). The authors generated these candidates with Codex (`code-davinci-002`).

Save the Spider archive as `$S/spider_data.zip` and the [LEVER archive](https://drive.google.com/file/d/1pxFSnQVZKTJ9uAeZWiMopMbP8pdWK7GI/view) as `$S/lever.zip`. The following command reads `spider/spider_codex_verification_dev.jsonl`, reruns the SQL on CPU and reuses the verifier scores from this repository. It covers 19,358 candidate positions across 1,032 questions.

```sh
"$PY" "$A/lever/capture.py" "$S/spider_data.zip" "$S/lever.zip" "$O/lever.jsonl.gz"
```

To score the same SQL again, place the [LEVER checkpoint and tokenizer](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d) in `$M/lever`. We used MPS on macOS. Set `--device` to `cpu` or `cuda` to use another device.

```sh
python3.13 -m venv "$W/lever"
LP="$W/lever/bin/python"
"$LP" -m pip install -r "$A/lever/requirements.txt"
"$LP" "$A/lever/score.py" "$S/lever.zip" "$M/lever" "$O/scores.jsonl" --device mps
"$PY" "$A/lever/capture.py" "$S/spider_data.zip" "$S/lever.zip" \
  "$O/lever-new.jsonl.gz" --scores "$O/scores.jsonl"
```

## Timed requests

### Existing candidates

The [BIRD preparation steps](#bird-inputs) produce `dpc.json.gz` and `ops.json.gz` for Figure 6. For each DPC judge we time 343 requests. For Gemma (`g9`) we time 1,528 OmniSQL requests. Each of three passes records both stops during the same selection.

```sh
for k in q7 q14 phi g9; do
  "$PY" "$A/live.py" --key "$k" --model "$M/$k" --images "$B" --dest "$O/live"
done
"$PY" "$A/live.py" --key q32 --model "$M/q32" --images "$B" --dest "$O/live" --shard
```

We used an RTX PRO 6000 for `q7` and `q14`, an A6000 for `phi` and `g9`, and two A6000s for `q32`. The `--shard` option requires two matching GPUs. Omit it if the model fits on a single GPU.

### New candidates

For Figures 6 and 7, `prepare20.py` builds `input.json` from 2,568 questions on BIRD and Spider. The 14B model generates eight candidates per question at each temperature. The worker executes the SQL and times selection. After both temperatures finish, `labels.py` compares the answers with the references.

```sh
"$PY" "$A/prepare20.py" "$S" "$S/spider_data.zip" "$S/picker.csv" "$B"
"$PY" "$A/live.py" --key fresh --generator "$M/q14" --model "$M/q7" \
  --adapter "$O/fit-20261219/selected" --images "$B" --dest "$O/live"
"$PY" "$A/labels.py" "$S" "$S/spider_data.zip" "$B" "$O/live" "$O/fresh-labels"
```

To match the paper's device assignments, run `live.py` twice with the same destination. Use `--cohort a6000` on the A6000 and `--cohort r6000` on the RTX PRO 6000. Without a cohort flag, one device handles both sets of questions. Report the two sets separately. The A6000 runs include Representative and, on BIRD at temperature 0.9, a comparison with batch inference.

The worker saves generation and selection separately. Rerun the same command to resume. If GPU memory is limited, run `live.py` with `--phase generate` and then `--phase select`. For a partial check of the results, pass `--partial` to `labels.py`.

## Changed databases

### BIRD

The replacement IDs identify the preview and the final SQL in `preds.json`. The first command records the tables and columns each statement reads. The next two run both statements and the reference on the original database, five copies with rows withheld and 25 copies with data added or changed. The [copy builder](../replay/copies.py) checks for new foreign-key violations. Append `--database california_schools` to either copy run to check one database.

```sh
"$PY" "$A/bird_reuse.py" "$S" "$O/bird" references
"$PY" "$A/bird_reuse.py" "$S" "$O/bird" deletion
"$PY" "$A/bird_reuse.py" "$S" "$O/bird" changes
```

Each database has its own `observations.csv.gz`. For weighted Split the withholding run also writes `initial_split.csv.gz` where replacements occurred. Table and column IDs are local to each run. Compare the preview and final SQL within the same question and file.

### Complete candidate lists

For the [list replay](../CANDIDATES.md), skip model setup. To rebuild its execution labels, use the paths from Setup and place `official-dev.zip` and `preds.json` in `$S`. No weights or training data are needed. These commands use Python 3.12 with SQLite 3.46.0. With conda you can create a separate environment using `conda create -n bird-copies -c conda-forge python=3.12 libsqlite=3.46.0` and activate it with `conda activate bird-copies`.

```sh
python -c 'import sqlite3; assert sqlite3.sqlite_version == "3.46.0"'
python -B "$A/list_copies.py" --source "$S" --work "$O/lists" --workers 4
python -B "$A/list_copies.py" --source "$S" --work "$O/lists" --workers 2 --retry
python -B "$A/pack_lists.py" --work "$O/lists" --out "$O/bird_copies.csv.gz"
gzip -dc "$O/bird_copies.csv.gz" > "$O/rebuilt.csv"
gzip -dc "$ROOT/data/selection/bird_copies.csv.gz" | cmp - "$O/rebuilt.csv"
```

Each worker builds one image at a time. The first command saves a checkpoint after each original or changed image. Repeat it to resume. For parallel runs on separate hosts, use disjoint `--jobs` files with one image per line (for example `financial.original.0` or `financial.repeat.2`). Combine the completed JSON files in one work directory before retrying. Keep the private work directory separate from the package.

The first pass allows 90 seconds and 650,000 rows per statement. A retry repeats the affected question with 420 seconds and 1,500,000 rows. Two slow references use an index on a disposable copy of the same data. Question 701 uses `users(Reputation)` and question 518 uses `legalities(status)`. For 518, which uses `LIMIT`, we compare the ordered result to an unindexed execution with the common table expression materialized. Any discrepancy triggers a direct unindexed retry. No candidate sees these indexes.

The exporter checks the copy inventories and compares result partitions on the statements shared with Section 6. The historical deletion log lacks a foreign-key count for the football database. The exporter checks this database against the [table-wise audit](../data/reuse/repair.csv) of the original image. The copy builder checks every changed image for new violations.

### Spider

Run [`prepare20.py`](#new-candidates) first. The `--fetch` option downloads missing [test databases](https://github.com/ramild/TestSuite/tree/bbbbfb1beb6a57da199b662b5f82543d01b60321) and checks them against [test_images.json](test_images.json). If you already have the files, put them in `$W/test-images` and omit `--fetch`.

```sh
"$PY" "$A/spider_reuse.py" "$S/spider_data.zip" "$B" "$W/test-images" "$O/tests" \
  --lever "$S/lever.zip" --fetch
```

This command uses the LEVER candidate IDs and the tests generated for each question. It also writes the row counts for the kennel example in Figure 1.

The 14B rows in Table 2 use a separate run with the 7B adapter and five test databases per schema. The commands below generate new candidates and identify the previews that the selector replaces. The number of pairs may vary between runs.

```sh
"$PY" "$A/pipeline20.py" "$B" "$M/q14" "$M/q7" "$O/fit-20261219/selected" "$O/spider-draws"
"$PY" "$A/spider_reuse.py" "$S/spider_data.zip" "$B" "$W/test-images" "$O/tests" \
  --draws "$O/spider-draws" --fetch
```

The output records agreement on ordered rows, multisets and sets. For a reference with `ORDER BY` and `LIMIT`, the script compares the sort keys immediately before and after the cutoff on the shared test databases. It checks the [recorded cases](../data/reuse/cutoff.csv) and any new disagreements. The [output index](../README.md#find-a-result) lists the corresponding results from the original runs.
