# Source guide

The [offline replay](README.md) uses the numerical observations included in the ZIP. It reconstructs selection decisions, counts and paired statistics. No original SQL, database images or model weights are needed for that step.

Fresh execution requires the upstream databases and candidate lists. This guide describes which inputs can be reacquired. [A100 measurements](a100/README.md) include the [model revisions and hashes](a100/models.json), score records and service traces. The projection scripts document the conversion of historical logs and require those logs. The fresh collection path below starts from upstream data and writes a separate set of observations. Even at the same seed, a new run can change the scores, winners and times.

The default replay exports twelve tables. Table 6 now shows minimum evidence and adaptive orders. The fixed controls from the previous release (`76024febbd08`) are in `results/evidence/fixed-controls.csv`. The vote called Table 8 in the [earlier protocol](BOUNDARY_PROTOCOL.md) appears in Table 9. The original Copeland counts remain in `results/checks/copeland-calls.csv`.

The [minimum evidence audit](workloads/evidence.md) needs only the archived pairwise judgments, result groups and existing replay outputs. The [structural comparison](workloads/exposure.md) uses the existing Mini-Dev and OmniSQL candidate and execution records without new judgments. The adaptive schedules were never timed. The [analysis plan](EVIDENCE_PROTOCOL.md) separates the primary checks from the later exploratory intersection.

The [workload analysis](STRUCTURE_PROTOCOL.md), [pair-order controls](workloads/orders.md), [GradeSQL and service checks](workloads/boundaries.md), [snapshot reconstruction](source/snapshots/README.md) and [cold voting regression](source/omni/ORDER.md) all run from the packaged records or fixtures. The optional upstream checks below re-read the original predictions or rerun SQL.

## Choose a reconstruction

| Task | Start here | Additional inputs |
|---|---|---|
| Recheck all Table 4 order flags | [Cold voting audit](source/omni/ORDER.md) | Three OmniSQL Spider projections, five-draw DPC Spider predictions and eight-draw OmniSQL BIRD predictions |
| Re-execute the 132 judge lists on both snapshots | [SQLite reconstruction](source/snapshots/README.md#optional-cpu-check-from-upstream-files) | Mini-Dev annotations, DPC candidate lists and both sets of eleven database images |
| Recompute all 211 syntax labels | [SQL audit](changes/README.md) | The original eight-draw BIRD predictions and SQLGlot 30.31.0 |
| Recheck all 48 Full blocks on identical judgments | [Paired replay](a100/judges/README.md) | None beyond the offline environment |
| Prepare the four main A100 inputs, then the three controls | [Build the panels](source/rebuild/README.md) and [verify the controls](acquisition/README.md#rebuild-and-check-the-inputs) | Original archives, SQLite images, tokenizer and model metadata. Local files may contain reversible tokens. |
| Recompute execution accuracy | [GradeSQL and voting](source/gold/README.md) and [LEVER and five-draw BIRD](source/rebuild/README.md) | Candidate lists, database files and references |
| Collect new scores, judge decisions and service times | [A100 run](acquisition/README.md) | Rebuilt inputs, the pinned weights and the measurement environment |
| Regenerate Luthor candidates and score the three Flash panels | [Flash instructions](source/flash/inference/README.md) | Database files, prompts and a compatible model environment. Fresh draws must pass the fingerprint checks to match historical inputs. |

Two inputs depend on the date. For the 500-question transfer panel, question 194 uses a timestamp consistent with the rounded values. For Flash, `local299` has an optional explicit date for prompt reconstruction. Both recipes check token or prompt digests. Neither identifies the historical clock time. Live SQL checks retain the current clock.

## Original sources and use terms

| Provider | Exact material | Access and distribution |
|---|---|---|
| Yale Spider | Spider 1.0 test and development SQLite files in `spider_data.zip`, SHA-256 `00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b` | Yale identifies its release as CC BY-SA 4.0. Underlying databases have separate origins. Reviewers acquire the archive from Yale. [Yale download and attribution](https://yale-lily.github.io/spider) |
| OmniSQL | Original ordered 7B, 14B and 32B predictions, authors' selected SQL, and author-era Spider2 SQLite images | The authors distribute the predictions for research analysis. The pinned prediction release identifies no separate archive-wide redistribution grant. The source scripts fetch the publisher's files and verify member digests. [Prediction archive and documentation](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results/README.md) · [Database archive](https://huggingface.co/datasets/seeklhy/OmniSQL-datasets/tree/e1db8bb10ef11f92eacd8d87801d716ba0e9e9be) |
| HKUST DPC | Five published Qwen2.5-Coder-7B-Instruct candidates per Spider test question | The pinned repository has an MIT software license. Questions and images come from Yale. [Candidate file](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json) · [Repository license](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/LICENSE) |
| Flash-SQLite and LuthorSQL | BF16 weights and card at `1d4e6363`. Seven strict Luthor snapshots from dataset revision `691ae356`. Each Luthor question has 32 generated positions. | The model card identifies Apache 2.0. Luthor's public dataset card identifies the license as “other” and describes pre-release research use. It links data sources with their own terms. The archive includes integer equivalence classes and numerical fingerprints. The exact project-generated SQL strings have been held privately. [Model card](https://huggingface.co/AlioLeuchtmann/flash-sqlite/blob/1d4e636366ad30d0fe5bc68027ccbf6e59b51aba/README.md) · [LuthorSQL source card](https://huggingface.co/datasets/IAMIbrahim/luthorsql-fresh-unseen/blob/691ae35675eca8fc456fc0681315ba3b61b4c020/README.md) |
| LEVER | A. Ni et al.'s verification archive `lever_verification_data.zip`, SHA-256 `6ac87f614a49b2c5d295f74459b100491a6d59c98dc6d44e7a02a042a4fd8ae7` and Spider-Codex T5 checkpoint at `3b7e3f57` | The original verification data, including generator probabilities, is CC BY-NC 4.0. The numerical derivative uses generator priors from that archive, replaces strings and outputs with classes, and adds measured scores and outcomes. The checkpoint's model metadata identifies Apache 2.0. [Authors' data, source and terms](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) · [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) · [Model](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d) · [ICML paper](https://proceedings.mlr.press/v202/ni23b.html) |
| BIRD | Development databases, eight-draw OmniSQL lists and five-draw DPC lists | See [the BIRD acquisition guide](source/bird/ACQUIRE.md) and [the judge inputs](a100/judges/README.md) for scope and provenance. |
| GradeSQL | Spider adapter and base model | The [model manifest](a100/models.json) identifies the weights. The [Spider roster](source/gradesql/roster.json) and [screening decisions](source/gradesql/screen.json) identify the balanced and competitive samples. |

## Reconstruct upstream observations

Set `ART` to the absolute path of the extracted package. Use a separate empty working directory for each recipe. These optional steps download third-party data or use files acquired separately. Keep the original data in private working storage and consult the upstream terms before redistribution.

### Execution voting from original SQL

Use Python 3.13 with `sqlglot==30.31.0`. This procedure obtains the original Yale release (about 206 MB) and the needed members of the 83 MB public OmniSQL prediction ZIP. `source/omni/inputs.json` pins archive members, all projected inputs and the database split. For an existing byte-identical Yale archive, add `--yale /path/to/spider_data.zip` to the first command.

```sh
python "$ART/source/omni/prepare.py"
for size in 7 14 32; do python "$ART/source/omni/observe.py" "$size" || exit 1; done
python "$ART/source/check_public.py" vote .
python "$ART/source/omni/witness.py"
```

The final command independently opens the racing database, makes an in-memory copy, changes one points value and checks both winners, foreign keys and integrity. The original scalar values are 4/4, then 3/4.

The five-draw comparison on the same 2,147 Spider questions uses the first five OmniSQL candidates and all five DPC candidates. With the same Python environment, use a new working directory and run the following commands.

```sh
python "$ART/source/spider-five/acquire.py"
python "$ART/source/spider-five/capture.py" --workers 4
```

The [BIRD recipe](source/bird/ACQUIRE.md) describes the eight-draw capture. The voting and scoring replays reuse the same frozen execution identities and retain failures. The [quality checks](a100/quality/README.md) include all 1,534 BIRD questions for work counts. Question 701 was excluded from primary accuracy because the gold execution timed out.

### Flash group verification

The SQLite check answers two questions for each pool. Did the same candidates finish, and did they return the same complete results as in the capture? It verifies the database image and each SQL string in slot order, executes each distinct string once per question, and compares status, column count, row count, ordered typed-row digest and duplicate-aware bag digest. It also checks the native Flash groups and all pairs of complete results against the published tape. Column labels are ignored. An error, timeout or capped execution has no complete result. Neither model weights nor reference answers are needed to check the SQL.

Set `ART` to the absolute path of the extracted reviewer package. Run each panel in its own empty working directory with Python 3.11 or newer. The JSON output gives the per-question checks and any differences. Compare the report to the matching panel in the published receipt, taking the database clock and SQLite version into account. The checker returns a nonzero status on a difference, including the earlier calendar-dependent digest for Spider 2.0-Lite described below.

**Qwen on Spider, 480 questions.** The acquisition script verifies the Yale database archive and the DPC candidate file, extracts the SQLite images and writes `policy.jsonl`. The checker uses the original 12 questions per database in the 40-database roster.

```sh
python3 "$ART/source/flash/acquire.py"
python3 "$ART/source/flash/check_sql.py" qwen policy.jsonl original --output qwen-sql.json
```

**OmniSQL on Spider 2.0-Lite, 32 questions.** The adapter reads the required members of the publisher's archive, checks their identities, and builds the original input with external knowledge.

```sh
CROSS="$ART/source/flash/cross_source"
python3 "$CROSS/omni.py" frame
python3 "$CROSS/omni.py" materialize
python3 "$CROSS/omni_evidence.py"
python3 "$ART/source/flash/check_sql.py" omni omni/inputs-v2.jsonl omni --output omni-sql.json
```

**Luthor, 28 questions.** Prepare the 32 prompts, then follow the [generation instructions](source/flash/inference/README.md#luthor-generation) for the 28 retained questions. The original 896 draws remain with the authors. The optional generator checks each new position against the original SHA-256. A different draw is a new observation. The offline replay includes all numerical inputs to Table 2.

```sh
python3 "$ART/source/flash/cross_source/prepare.py"
python3 "$ART/source/flash/inference/generate.py" luthor
```

For each complete candidate, the checker compares against the contract study's full-result capture. Where the original scoring run also recorded an ordered digest, it checks that earlier observation separately. The query in zero-based slot 6 of Spider 2.0-Lite `local299` computes a date from SQLite's current clock. Its result differs across capture dates even when it remains in the same question-local group. Review its reported digest difference with the date of the rerun. Opaque slots preserve their historical status in the offline replay.

The [per-question verification receipt](source/flash/sql-check-receipt.json.gz) records every enrolled question. The totals below count candidate slots. A complete slot returned a full sequence of rows. Repeated slots count at their sampled positions. The 12 timeout slots span four questions.

| Candidate source | Questions | Complete slots checked | SQL errors | Timeout slots |
|---|---:|---:|---:|---:|
| Qwen/Spider, publisher SQL | 480 | 2,296 | 104 | 0 |
| OmniSQL/Spider 2.0-Lite, publisher SQL | 32 | 214 | 39 | 3 |
| Luthor, retained project draws | 28 | 867 | 20 | 9 |

All 3,377 successful slots matched the contract study's arity, row count, ordered digest and bag digest on this rerun. Native Flash groups and full-result equality agreed on all 540 pools. The earlier scoring capture is available as an additional value comparison for the two cross-source panels. Of its 1,081 comparable digests, 1,080 matched. The remaining digest is the date-sensitive result described above.

### LEVER individual scores

In a new directory, save the authors' verification ZIP as `lever.zip` and the Yale release as `spider_data.zip`. For the model path, put the official checkpoint files in its subdirectory `lever-model` including the 891,697,151-byte `pytorch_model.bin` (SHA-256 `702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf`). The SQL recipe runs on CPU. The optional inference step needs PyTorch, Transformers, pandas, a compatible tokenizer and a CUDA device for the command shown. It checks the original archive and member hashes, 20 image hashes, ordered slots and generator priors. A two-second bound and a 200,000-row cap are part of the historical interface.

```sh
python "$ART/source/lever/capture.py" spider_data.zip lever.zip
python "$ART/source/check_public.py" lever .
python "$ART/source/lever/score.py" --device cuda
python "$ART/source/check_public.py" lever .
```

The first comparison checks execution classes and opacity flags. After `score.py`, the same comparison additionally reports fresh score-vector and winner agreement. A new score vector can change both the winning SQL and the work counts.

For the synthetic database states and the targeted change on Spider question 282, see the [SQLite replay](snapshot/README.md). The [five-draw BIRD transfer](a100/engines/README.md) uses LEVER with frequency-based priors.
