# Flash-SQLite candidate generation and scoring

The offline replay uses the scores and native result groups in the [Flash tape](../../../tapes/flash.jsonl.gz). From the package root, `python3 source/flash/inference/check.py` verifies the mapping from 540 questions and 3,552 candidate positions to 443 scored representatives. Full scores one representative per successful group on questions with multiple groups. R and G each use 393 scores.

These scripts reconstruct the original inference inputs and optionally run the model. The separate [A100 layout check](../../../a100/pointwise/README.md) covers four questions. It does not produce the full score vector.

## Inputs and environment

Set `ART` to the absolute package root and `F="$ART/source/flash/inference"`. Follow the [source guide](../../../SOURCE_GUIDE.md#flash-group-verification) in separate private working directories for Qwen, OmniSQL and Luthor. Keep any generated candidates and database contents in private storage. For Luthor, use the preparation command first, then the generation procedure below.

Prompt checks require Python 3.11 or newer with assertions enabled. The original inference code used Python 3.12, MLX 0.32.5, mlx-lm 0.32.2, Transformers 5.24.1 and safetensors 0.8.0. Only the optional inference steps need MLX and a compatible machine. Example environment and pinned [model](../../../a100/models.json) download for those steps:

```sh
python3.12 -m venv flash-env
. flash-env/bin/activate
python -m pip install mlx==0.32.5 mlx-lm==0.32.2 transformers==5.24.1 safetensors==0.8.0
export FLASH="$PWD/flash-model"
python -c 'from huggingface_hub import snapshot_download; import os; snapshot_download("AlioLeuchtmann/flash-sqlite", revision="1d4e636366ad30d0fe5bc68027ccbf6e59b51aba", local_dir=os.environ["FLASH"])'
```

The loader verifies the weights, tokenizer and configuration file hashes. Reuse the same environment and absolute `FLASH` path in each working directory.

## Luthor generation

The [preparation step](../cross_source/prepare.py) produces 32 prompts. The original roster includes four questions from each of seven databases. We keep its 28 IDs and exclude the four f1_2026 questions. The first command recomputes all 28 prompts and checks their hashes using the seven source images. The second generates the candidates in a new private directory.

```sh
python3 "$F/generate.py" luthor
python3 "$F/generate.py" luthor --model "$FLASH" --output generated
python3 "$ART/source/flash/check_sql.py" luthor generated/pool.jsonl luthor/databases --output luthor-sql.json
```

The seed is the first eight hex digits of the SHA-256 of `fair-gen-32-v1|` followed by the question ID, interpreted as an integer. Each prompt uses two batches of 16 draws, top 20 followed by top-p 0.95 and at most 2,048 new tokens. The extractor takes the last fenced SQL block or an empty string. The sampler records all positions. It compares the 896 SQL hashes with the [original ordered fingerprints](../cross_source/slot-sha256.json) and writes any differences to `generated/comparison.json`. A mismatch returns nonzero, even if the new SQL would produce the same rows. Regeneration can vary by environment. The original draws are author-held. Only a matching candidate file supports exact reconstruction of the scoring inputs.

## Check the prompts and score the representatives

Run each panel's commands in the working directory containing its source data. Check the complete execution outcomes and group memberships with [check_sql.py](../check_sql.py) as described in the source guide. The scoring step holds the published group assignments fixed, checks the ordered candidate hashes and database images, and re-executes the first representative of each scored group to rebuild its prompt.

```sh
# Qwen on Spider
python3 "$F/score.py" qwen policy.jsonl original qwen-prompts.json
python3 "$F/score.py" qwen policy.jsonl original qwen-scores.json --model "$FLASH"

# OmniSQL on Spider 2.0-Lite
python3 "$F/score.py" omni omni/inputs-v2.jsonl omni omni-prompts.json
python3 "$F/score.py" omni omni/inputs-v2.jsonl omni omni-scores.json --model "$FLASH"

# Luthor with a hash-matched candidate file
python3 "$F/score.py" luthor generated/pool.jsonl luthor/databases luthor-prompts.json
python3 "$F/score.py" luthor generated/pool.jsonl luthor/databases luthor-scores.json --model "$FLASH"
```

Qwen uses one full prompt per representative. OmniSQL and Luthor share a prefetched prefix within a question and score one suffix at a time. Each probability normalizes the Yes and No logits. Reports with inference include the fresh and recorded scores, changed winners and Full/R/G work counts. Check any discrepancies before using the new observations. The scripts leave the published scores intact.

The source check for this release matched all 3,552 SQL positions, all 28 generation prompts, 273/273 Qwen scoring prompts, 42/42 Luthor scoring prompts and 127/128 OmniSQL scoring prompts. The difference was zero-based position 6 on Spider 2.0-Lite `local299`. Its SQLite result depends on the current date. The default check reports the difference and exits nonzero. Fresh model inference was not repeated for this release.

## Optional recovery of the date-sensitive model input

Run the following command from the OmniSQL working directory to reconstruct just the affected scoring input. The same option can be added to the OmniSQL command with `--model` and a new output file.

```sh
python3 "$F/score.py" omni omni/inputs-v2.jsonl omni dated-prompts.json --local299-date 2026-11-30
```

The archived score file's modification date (November 30, 2026 UTC) suggested a date to test. The program executes the unchanged candidate on a separate read-only connection where SQLite DATE calls using the current time receive that explicit date. SQLite still applies all modifiers. The original SQL remains in the prompt. Only the preview for `local299`, position 6, uses this override. The report retains both the unmodified check and the date-specific checks against the original ordered result digest and prompt digest. The command fails if the requested reconstruction differs.

This recovered all 128 OmniSQL prompt hashes and thus 443/443 across the three panels. November 29 also reproduced the two digests for this position, while December 1 did not. The matching date identifies an equivalent input for inference. It does not establish the exact acquisition time or change the live SQLite verification, group assignments or archived scores.
