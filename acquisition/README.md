# Optional input checks and acquisition

The [default replay](../README.md) runs on a CPU from recorded decisions. The steps here let readers trace the inputs or run the original collection code separately. Each step has its own dependencies. Run commands from the artifact root with Python 3.12 and assertions enabled.

## Check the accuracy labels and earlier result groups

Download the [previous archive](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/0916ef494816b9df3a88cf4065000eb04326e9d0/reviewer-artifact.zip) and point the audit at its extracted `package` directory. The four required files can also be read from a checkout of that revision if all four paths are present.

```sh
python acquisition/verify_labels.py --previous /path/to/old/package
```

The script checks the four file hashes before joining by question, then checks every original SQL digest and repeated draw. See [the source guide](../SOURCE_GUIDE.md) for the coverage of that join.

## Reconstruct the private prompts

Use an empty private folder outside this repository. The reconstruction checks source files, candidate order and prompt hashes, reads the schema from immutable SQLite images and encodes the GradeSQL inputs. It reuses the observed execution groups. It never submits any generated SQL or calls a model.

```sh
python -m pip install tokenizers==0.23.3
WORK="$(mktemp -d)"
python acquisition/prepare.py --work "$WORK" --fetch
(cd "$WORK/a100-supplement" && bash run.sh check)
```

To verify the public syntax counts independently, use only the two prediction files named `candidates.json` and `preds.json` in the table below. This optional step has no database or GPU dependency. It checks the input hashes and compares the counts byte for byte with `data/operators.jsonl.gz`.

```sh
python -m pip install sqlglot==30.37.0
python -B acquisition/sql_counts.py --source "$WORK/source"
```

After private input reconstruction the equivalent check is `python -B acquisition/sql_counts.py --expanded "$WORK/a100-supplement/expanded.json.gz"`.

The optional `--fetch` flag requests missing files from the original providers. Availability of those endpoints and range downloads varies. To use local files, omit the flag and prepare `$WORK/source/` as follows. [The pins](pins.json) specify each digest.

| File | Provider input |
|---|---|
| `annotations.json` | Mini-Dev SQLite annotation JSON named by `annotations` |
| `candidates.json` | DPC five-draw Qwen2.5-Coder-7B-Instruct JSON named by `candidates` |
| `official-dev.zip` | BIRD Dev archive named by `full_dev`. Alternatively supply `dev.json` and all 11 `db/<database>.sqlite` files extracted from the nested archive. |
| `preds.json` | `OmniSQL_eval_results/OmniSQL-7B_dev_bird/sampling_.json` in the [prediction download](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results/README.md) |
| `tokenizer.json` | OmniSQL-7B tokenizer named by `grade_tokenizer` |

The output directory must be new. Input verification checks the uncompressed payload before rebinding compression-dependent hashes in the private copy. The offline check exercises the measured runner's scoring logic, prompt checks, schedule and interruption fixtures. It does not require a GPU. Keep reconstructed provider files and prompts private.

## Trace the new DPC result groups

Use `python acquisition/dpc_groups.py --source "$WORK/source"` after staging. This checks all 11 image digests, DPC candidate hashes and draw positions. To re-execute the 1,646 pinned candidates read-only and compare their statuses and result groups, append `--execute`. The routine is isolated from the replay. It never replaces the recorded groups. SQLite versions and load-sensitive time limits can affect fresh executions. The original CPU versions and two capped observations are documented in the [source guide](../SOURCE_GUIDE.md).

## Optional independent measurements

Only this section requires GPU time. [The frozen plan](runner/PROTOCOL.md), [model revisions](runner/models.json) and [dependency locks](runner/locks) belong to the original run. Operator messages in the runner are in Chinese. The scripts use Linux, Python 3.11 or 3.12, a single dedicated 80 GB A100 and local inference. A fresh setup needs roughly 230 GB of free storage for model weights, environments and scratch files. Use persistent storage for `WORK` on the allocated machine.

```sh
cd "$WORK/a100-supplement"
bash run.sh prepare
bash run.sh run
bash run.sh verify
```

Preparation can download software and weights. The run uses the local cache. Rerun the same command from the same directory to resume a partial collection. `bash run.sh status` reports completed stages. The two environments serve pairwise and pointwise models separately. A new acquisition has its own judgments and wall clocks. Use the frozen observations for exact comparisons with the paper.

The directory `runner/` holds the original acquisition programs. Reconstructed input archives replace the private payloads. The root and repeat manifests omit operator notes, and the root manifest records the resulting repeat manifest. The small `repeat/references.json.gz` contains earlier numerical reference decisions. It contains no prompts. The historical timing control in the offline replay stays separate from the two repeat sessions.
