# Reconstruct the evaluation inputs

Use this optional path for a fresh acquisition. The [offline replay](../../README.md) works without the original databases, predictions, tokenizer files or model weights. The outputs below contain third-party material, including reversible token IDs. Keep the workspace private and follow the [upstream terms](../../SOURCE_GUIDE.md).

## Prepare a workspace

Set `ART` to the absolute path of the extracted artifact. Set `WORK` to a new, empty directory outside it. If you already copied the acquisition tree, skip the copy below. The tested preparation environment used CPython 3.13 and the [pinned dependencies](requirements.txt). The GPU runner uses its own environments.

```sh
mkdir -p "$WORK/source"
cp -R "$ART/acquisition/." "$WORK/"
python3 -m venv "$WORK/preparation"
PY="$WORK/preparation/bin/python"
"$PY" -m pip install -r "$ART/source/rebuild/requirements.txt"
```

Obtain the [LEVER verification archive](https://drive.google.com/file/d/1pxFSnQVZKTJ9uAeZWiMopMbP8pdWK7GI/view) from [its authors](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) and place the original ZIP at `$WORK/source/lever.zip`. Run the following commands with Python assertions enabled.

```sh
"$PY" "$ART/source/rebuild/build.py" --work "$WORK" --fetch
"$PY" "$ART/source/rebuild/gold.py" --work "$WORK"
export A100_BIRD_DB="$WORK/source/db"
```

The first command retrieves missing upstream inputs, verifies SHA-256 and constructs four files. The second checks Spider's 19,358 archived execution-match labels against all 1,032 LEVER records, with SQL and database identity checks. Continue with the [acquisition scripts](../../acquisition/) for controls, preflight and fresh measurements.

## Inputs and checks

The [source pins](sources.json) and [BIRD release manifest](../bird/inputs/sources.json) specify the original snapshots. The downloader checks preexisting files before use. To operate offline, provision these files in `$WORK/source/` and omit `--fetch`.

- `dev.json` and `db/<name>.sqlite` come from the eleven June 2024 BIRD full development images. The downloader can also unpack a pinned `official-dev.zip` into this layout.
- `annotations.json` is the archived BIRD Mini-Dev question file. `candidates.json` contains DPC's five Qwen2.5-Coder draws. The judge and engine subset uses 12 questions per database, fixed by the [published roster](../../a100/judges/pools.json.gz). The builder reads only question IDs and SQLite equality classes from this roster.
- `preds.json` is the eight-draw OmniSQL release member `OmniSQL_eval_results/OmniSQL-7B_dev_bird/sampling_.json`. The downloader uses the [range reader](../zip_source.py). `tokenizer.json` is the base OmniSQL tokenizer. The separate LEVER tokenizer lives under `model/`.
- `spider_data.zip` is the Yale Spider archive. Keep the original ZIP, including the development databases. `lever.zip` supplies questions, original SQL, generator priors and recorded execution previews.

| Part | File relative to WORK | Validation |
|---|---|---|
| panel | `a100-rerun/panel.json.gz` | 132 questions, 605 distinct SQL candidates, 1,129 canonical prompts with their original orientations |
| grade | `a100-rerun/grade/inputs.json.gz` | All 8,458 token and SQL input hashes on 1,534 BIRD questions, including inputs filtered out before scoring |
| engines | `a100-runner/engines/data/bird-pools.json.gz` | 660 draw positions with frequency priors, read-only SQLite previews and LEVER tokens |
| spider | `a100-runner/lever/data/spider-panel.zip` | Original records at 1,870 positions, archived token fingerprints and all 19 database images |

Use `--parts panel grade` or any subset of these names to build only missing outputs. Existing outputs are preserved. Use a fresh destination to repeat a build. Content checks operate on decompressed bytes or ZIP members because the compression library can change archive headers or encoding. The [input digests](../../acquisition/input-pins.json) and [Spider member digests](../../acquisition/a100-runner/lever/data/members.json) identify the exact required inputs. Changes in SQLite behavior, timeout outcomes or tokenization can invalidate the reconstruction. Inspect those differences before collecting new times.

## Transfer LEVER on BIRD

For the separate 500-question transfer study, obtain the [Mini-Dev archive](https://bird-bench.oss-cn-beijing.aliyuncs.com/minidev.zip) and place the eleven SQLite files directly in `$WORK/source/mini-db/` under the names in `sources.json`. These have a different set of file hashes from the full development images. The DPC candidates and tokenizer are shared with the previous steps.

```sh
"$PY" "$ART/source/rebuild/transfer.py" --work "$WORK"
"$PY" "$ART/source/rebuild/transfer.py" --work "$WORK" --judges-only --gold
"$PY" "$ART/source/rebuild/transfer.py" --work "$WORK" --score --gold --fetch
```

The first command rebuilds and checks 2,500 token sequences and their frequency priors. The second compares execution-accuracy labels for the same 132 questions as the judges, in source order after removing duplicate SQL. The last optionally retrieves the original checkpoint and recomputes all 500 questions with singleton FP32 CPU scoring and gold execution. The outputs under `WORK` are private JSONL files. The program reports changed scores, execution outcomes and labels separately. Each gold query gets a 30-second cutoff and a 120-second retry after hitting the limit. Question 701 exceeded the historical cutoff and is excluded only from primary accuracy. A different machine may complete it in time.

One candidate on question 194 uses the SQLite clock. For token verification the code reconstructs the displayed values using one timestamp consistent with the original rounded output and checks the entire token sequence against its recorded digest. This procedure cannot identify the original instant or the unrounded output. Fresh execution accuracy still uses the unmodified SQL. This candidate falls outside the common 132-question panel.
