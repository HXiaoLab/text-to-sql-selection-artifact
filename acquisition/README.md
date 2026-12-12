# Collect a new A100 run

Use [the public replay](../a100/README.md) to reproduce the reported tables from the recorded decisions and times. Use this directory to collect **new** scores, judgments and measurements. It contains the study's measurement kernels, a common launcher, input builders, version locks and CPU checks. A second invocation can change individual decisions, timing and even which comparisons are issued. Keep the two sets of records separate.

## Rebuild and check the inputs

Start with the [input guide](../source/rebuild/README.md). Follow **Prepare a workspace** through the four panel builds in a new private directory outside the artifact. Retain its absolute `ART`, `WORK` and `PY` paths. The preparation environment uses CPython 3.13. The GPU environments are separate.

```sh
cd "$WORK"
"$PY" -B build_controls.py --artifact "$ART" --fetch
"$PY" -B verify.py --artifact "$ART"
python3 -B collect.py list
```

The control builder also retrieves the Spider test draws from [OmniSQL](../source/omni/prepare.py) and [DPC](../source/flash/acquire.py). For offline preparation put the exact files at `source/omni-sampling.json` and `source/Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json` under `WORK` and omit `--fetch`. The builder uses the original LEVER archive, Spider images and tokenizer from the previous step. It checks 479 GradeSQL inputs, 12 Flash prompts and the sequences at 19,358 LEVER positions. It derives the length-sorted LEVER batches of 12 and uses the public question-local identifiers for result and SQL equality.

[verify.py](verify.py) checks [uncompressed digests](input-pins.json), [ZIP members](a100-runner/lever/data/members.json), engine images, prompt hashes, model input counts and all 6,774 archived judgments against [the public pools](../a100/judges/pools.json.gz). It also tests stopping, interruption, resumption, tamper detection and the 32B knockout using a simulated judge. These tests make no model calls. The resulting `a100-rerun/SHA256SUMS.json` binds the reconstructed files in this workspace, including local compression headers. Keep Python assertions enabled.

## Set up the measurement host

Use a non-root account on Linux x86-64 with CPython 3.11 or 3.12, a CUDA driver compatible with the [pinned libraries](a100-runner/locks/) and one exclusively allocated A100 80 GB. The study used a PCIe card. Expose exactly that card through `CUDA_VISIBLE_DEVICES` before the measurement commands. Allow space for all seven [model snapshots](a100-runner/models.json), Python environments, database copies and logs. Keep `A100_BIRD_DB` pointed at the directory of eleven full development images. It defaults to `$WORK/source/db`.

```sh
cd "$WORK"
python3.11 -B collect.py prepare
python3.11 -B collect.py smoke
python3.11 -B collect.py run
```

`prepare` installs three isolated environments under `.envs` and downloads the pinned revisions. To reuse matching environments set `A100_POINT_PYTHON`, `A100_VLLM_PYTHON` and `A100_FLASH_PYTHON` to their interpreters. Local snapshots can be supplied through `A100_MODEL_LEVER`, `A100_MODEL_GRADE`, `A100_MODEL_ADAPTER`, `A100_MODEL_FLASH`, `A100_MODEL_Q7`, `A100_MODEL_Q14` and `A100_MODEL_Q32`. Downloads are disabled during measurement. The launcher validates the relevant hashes and runs one stage at a time. Smoke tests use reduced panels and skip the exhaustive matrices.

## Stages and records

Select a subset with, for example, `python3.11 -B collect.py run --only matrices judges`. Each full stage writes to `capture/<stage>/`. The smoke directories are `capture-smoke/<stage>/` and `capture/judges-smoke/`.

| Stage | Scope and main output | Public cross-check |
|---|---|---|
| `lever-full` | Singleton and length-batched FP32 LEVER on 1,032 Spider questions. Per-question scores and `summary.json` | [Verifier scores](../a100/pointwise/README.md) |
| `grade`, `flash` | Native GradeSQL decoding and first-token control on 120 Spider questions. Flash singleton and mixed layouts on four questions. Each writes `summary.json` | [Numerical controls](../a100/pointwise/README.md) |
| `prepaid`, `batch` | SQLite service on 100 Spider questions with complete results or on-demand retrieval. Two passes and widths 1, 2, 4, 8 and 16 in the sweep. See `services.jsonl` | [Timing](../a100/pointwise/README.md) |
| `generation-vllm` | Five fresh Qwen2.5-Coder-7B draws per question and LEVER service. See `services.jsonl` | [Generation](../a100/pointwise/README.md) |
| `native` | Local PostgreSQL 16.2 and DuckDB 2.0.1, 132 BIRD and 100 Spider questions, two passes, three policies. See `results.json` | [Engine ledger](../a100/engines/README.md) |
| `quality` | FP16 GradeSQL on 7,895 eligible inputs over 1,534 BIRD questions. Per-input seeds and native decoding in `a100-rerun/grade/`. See `questions/` and `summary.json` | [BIRD work and EX](../a100/quality/README.md) |
| `matrices` | Two prompt orders on 1,129 pairs, for 7B, 14B and 32B. See `references.json.gz` and `comparison.json` | [Copeland](../a100/judges/README.md) and [knockout](../a100/pairwise/README.md) |
| `judges` | Eight rounds per size and protocol with five arms. See `cells.csv`, `rounds.csv`, `paired.csv`, `live-full.csv` and `audit.json` | [Repeated service](../a100/judges/README.md) |

### Check the judgments

[matrices.py](a100-rerun/matrices.py) makes fresh requests for both orders and computes Copeland costs and the 32B source-order knockout from the first order. The output separates `archived` and `acquired`, stores all 132 knockout winner indices and counts changed judgments and changed winners. The archived knockout requires 473 calls for Full and R and 357 for G. Fresh totals may differ. The acquisition uses an independent one-prompt request schedule. It does not reconstruct the original server's batch composition.

The [live service](a100-rerun/run.py) keeps the archived reference for drift checks. It never substitutes the newly collected matrices for decisions. The single-order offered rates come from [the recorded calibration](a100-rerun/references.json.gz). The dual-order rate uses 90% of a separate drained Full calibration. The BF16 vLLM server uses prefix caching. Up to eight requests and two calls per request can be in flight. The [plan](a100-rerun/design.py) reverses each shuffled arm order in the adjacent round. Latency starts at the scheduled arrival.

After completing the full run, verify the raw receipts and repeat the [within-request check](../a100/judges/paired_replay.py) on the new Full blocks. Use a fresh output directory.

```sh
cd "$WORK"
RERUN_OUT="$WORK/capture/judges" "$PY" -B a100-rerun/run.py verify
"$PY" -B a100-rerun/grade/grade.py verify "$WORK/capture/quality"
"$PY" -B paired_capture.py --artifact "$ART" --output "$WORK/paired-new"
```

The last command reconstructs call indices from the 48 Full blocks. Its CSV uses the same columns as the public paired replay. Compare the two SQL and result mismatch counts with `live-full.csv`, which compares separate invocations.

### Resume and protect the data

Repeat the original command in the same workspace to reuse completed work. The launcher locks the workspace and compares input and code digests. The matrix collector rechecks completed groups of up to 64 decisions. The live service verifies completed blocks and retains interrupted attempts separately. Use a fresh workspace if you change models, code, input files or measurement conditions. Keep raw outputs and the entire scratch directory private. They may include SQL, token sequences, prompts, database contents, local paths and hardware information. See the [source guide](../SOURCE_GUIDE.md) for access and redistribution boundaries.
