# Data access and independent reconstruction

The current paper's [evidence map](README.md#where-to-find-a-result) gives its table and figure numbers. The [native BIRD and pairwise guide](measurements/bird/README.md), [systems guide](measurements/systems/README.md) and [appendix guide](measurements/appendices/README.md) describe the inputs for the latest comparisons and distinguish recorded decisions or timestamps from recomputed statistics.


The offline experiment starts at four recorded interfaces. Each has the original sampling positions, the equality information actually visible at service time, and the possible result or score returned on payment. All 99,558 paired decision bills are check targets. An additional source-based route opens the database or model again. SQL deadlines, relative row order without an ordering requirement, floating-point kernels and generation can vary between installations. Each comparison below reports or rejects the discrepancy at the level where it arises.


## Scheduling data and software

The complete numerical inputs for the scheduling analyses are already inside the reviewer ZIP. The [scheduling guide](new/section5/README.md) maps each table to its raw execution or verifier ledger, the training folds, the two score-prior fits and the generated outputs. Use `python3 run.py --scheduling-only --output schedule-results` to run this part independently. No new candidate generation or verifier inference is needed.


The [snapshot and engine audit](new/snapshot-audit/README.md) records identities, complete-result fingerprints and execution outcomes. Its offline check reads only the redistributable records. For SQL execution from the original strings, the module explains how to obtain the original upstream archive and database files.

## Original sources and use terms

| Provider | Exact material | Access and distribution |
|---|---|---|
| Yale Spider | Spider 1.0 test and development SQLite files in `spider_data.zip`, SHA-256 `00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b` | Yale identifies its release as CC BY-SA 4.0. Underlying databases have separate origins. Reviewers acquire the archive from Yale. [Yale download and attribution](https://yale-lily.github.io/spider) |
| OmniSQL | Original ordered 7B, 14B and 32B predictions, authors' selected SQL, and author-era Spider2 SQLite images | The authors distribute the predictions for research analysis. The pinned prediction release identifies no separate archive-wide redistribution grant. The source scripts fetch the publisher's files and verify member digests. [Prediction archive and documentation](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results/README.md) · [Database archive](https://huggingface.co/datasets/seeklhy/OmniSQL-datasets/tree/e1db8bb10ef11f92eacd8d87801d716ba0e9e9be) |
| HKUST DPC | Five published Qwen2.5-Coder-7B-Instruct candidates per Spider test question | The pinned repository has an MIT software license. Questions and images come from Yale. [Candidate file](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json) · [Repository license](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/LICENSE) |
| Flash-SQLite and LuthorSQL | BF16 weights and card at `1d4e6363`. Seven strict Luthor snapshots from dataset revision `691ae356`. Each Luthor question has 32 generated positions. | The model card identifies Apache 2.0. Luthor's public dataset card identifies the license as “other” and describes pre-release research use. It links data sources with their own terms. The archive includes integer equivalence classes and numerical fingerprints. The exact project-generated SQL strings have been held privately. [Model card](https://huggingface.co/AlioLeuchtmann/flash-sqlite/blob/1d4e636366ad30d0fe5bc68027ccbf6e59b51aba/README.md) · [LuthorSQL source card](https://huggingface.co/datasets/IAMIbrahim/luthorsql-fresh-unseen/blob/691ae35675eca8fc456fc0681315ba3b61b4c020/README.md) |
| LEVER | A. Ni et al.'s verification archive `lever_verification_data.zip`, SHA-256 `6ac87f614a49b2c5d295f74459b100491a6d59c98dc6d44e7a02a042a4fd8ae7`; Spider-Codex T5 checkpoint at `3b7e3f57` | The original verification data, including generator probabilities, is CC BY-NC 4.0. The numerical derivative uses generator priors from that archive, replaces strings and outputs with classes, and adds measured scores and outcomes. The checkpoint's model metadata identifies Apache 2.0. [Authors' data, source and terms](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) · [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) · [Model](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d) · [ICML paper](https://proceedings.mlr.press/v202/ni23b.html) |
| TableQA | ZhuiyiTechnology test data, two public competition submissions and a separate project-generated eight-draw panel | TableQA specifies academic use and prohibits commercial use and unauthorized redistribution. Get the questions and images directly from the publisher. Ted469 has no top-level license file at its revision. Yangj96 includes a BSD 3-Clause software license. Each submission is fetched from its origin. Exact eight-draw completions are absent from the reviewer archive. [TableQA release and terms](https://github.com/ZhuiyiTechnology/TableQA/tree/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c) · [Ted469 release](https://github.com/Ted469/Games_NL2SQL/tree/5c5c26af995f1f09aa00bd8d339eb4031b91a0ea) · [Yangj96 release](https://github.com/yangj96/nl2sql/tree/2cb0a38f56bee44d207072136a9f1c31419ece83) |

## Running the original interfaces

Run these recipes in a **new scratch directory per panel**, on a worker appropriate for the experiment. Before changing directories, set `ART` to the absolute path of the unpacked reviewer archive. The commands below are POSIX shell examples. They need no access to the authors' working repositories. Local downloads, materialized questions and raw outputs belong in the scratch directory. Original timing is a hardware observation. Keep a rerun's measurements distinct.

### Execution voting from original SQL

Use Python 3.13 with `sqlglot==30.31.0`. This procedure obtains the original Yale release (about 206 MB) and the needed members of the 83 MB public OmniSQL prediction ZIP. `source/omni/inputs.json` pins archive members, all projected inputs and the database split. For an existing byte-identical Yale archive, add `--yale /path/to/spider_data.zip` to the first command.

```sh
python "$ART/source/omni/prepare.py"
for size in 7 14 32; do python "$ART/source/omni/observe.py" "$size" || exit 1; done
python "$ART/source/check_public.py" vote .
python "$ART/source/omni/witness.py"
```

The final command independently opens the racing database, makes an in-memory copy, changes one points value and checks both winners, foreign keys and integrity. The original scalar values are 4/4, then 3/4.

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

**Luthor, 28 questions.** The database images and questions are public. The 32 original SQL draws per question were generated for this study and are held privately. We checked the retained strings against their 896 slot digests and executed them on the seven enrolled images. The default package replays the recorded outcomes. To repeat the SQL check, supply the matching ordered pool or regenerate it. A different draw can be studied separately. It cannot verify the original slot.

```sh
CROSS="$ART/source/flash/cross_source"
python3 "$CROSS/prepare.py"
python3 "$CROSS/generate.py" "$FLASH" luthor/inputs.jsonl "$CROSS/prepare.py" luthor/flash-card.md generated --rank 4
python3 "$ART/source/flash/check_sql.py" luthor generated/pool.jsonl luthor/databases --output luthor-sql.json
```

The generation command needs the Flash checkpoint. The SQL check alone can use a retained pool with the same slot digests. For each complete candidate, the checker compares against the contract study's full-result capture. Where the original scoring run also recorded an ordered digest, it checks that earlier observation separately. The query in zero-based slot 6 of Spider 2.0-Lite `local299` computes a date from SQLite's current clock. Its result differs across capture dates even when it remains in the same question-local group. Review its reported digest difference with the date of the rerun. Opaque slots preserve their historical status in the offline replay.

The [per-question verification receipt](source/flash/sql-check-receipt.json.gz) records every enrolled question. The totals below count candidate slots. A complete slot returned a full sequence of rows. Repeated slots count at their sampled positions. The 12 timeout slots span four questions.

| Candidate source | Questions | Complete slots checked | SQL errors | Timeout slots |
|---|---:|---:|---:|---:|
| Qwen/Spider, publisher SQL | 480 | 2,296 | 104 | 0 |
| OmniSQL/Spider 2.0-Lite, publisher SQL | 32 | 214 | 39 | 3 |
| Luthor, retained project draws | 28 | 867 | 20 | 9 |

All 3,377 successful slots matched the contract study's arity, row count, ordered digest and bag digest on this rerun. Native Flash groups and full-result equality agreed on all 540 pools. The earlier scoring capture is available as an additional value comparison for the two cross-source panels. Of its 1,081 comparable digests, 1,080 matched. The remaining digest is the date-sensitive result described above.

**Optional verifier inference.** The original setup used Python 3.12, MLX 0.32.5, mlx-lm 0.32.2, Transformers 5.24.1 and safetensors 0.8.0 on Apple Silicon. Set `FLASH` to the local Flash-SQLite checkpoint directory, including its tokenizer. The 4.43 GB `model.safetensors` has SHA-256 `e3dc91463914589c961195f0d599b64ad5a448505d357ab4cac3b9e29acdf0e2`. In the respective scratch directories, use the following commands for fresh scores. The Qwen preparation also constructs a historical enrichment set. The checker retains the 480 primary questions.

```sh
# Qwen
python3 "$ART/source/flash/prepare.py" . .
python3 "$ART/source/flash/forward.py" ledger "$FLASH" prompts.jsonl groups.jsonl
python3 "$ART/source/check_public.py" qwen .
# Optional timing on the four prespecified contested questions
python3 "$ART/source/flash/clock.py" . "$FLASH" timing

# OmniSQL on Spider 2.0-Lite
python3 "$ART/source/flash/cross_source/score.py" omni "$FLASH" omni/inputs-v2.jsonl groups.jsonl
python3 "$ART/source/check_public.py" omni .

# Luthor
python3 "$ART/source/flash/cross_source/score.py" luthor "$FLASH" generated/pool.jsonl groups.jsonl
python3 "$ART/source/check_public.py" luthor .
```

### LEVER individual scores and fresh device times

In a new directory, save the authors' verification ZIP as `lever.zip` and the Yale release as `spider_data.zip`. For the model path, put the official checkpoint files in its subdirectory `lever-model` including the 891,697,151-byte `pytorch_model.bin` (SHA-256 `702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf`). Use a compatible remote worker. The original singleton used Python 3.13, PyTorch 2.15.0, Transformers 4.57.6, pandas 3.1.1, sentencepiece 0.2.3 and MPS. The SQL recipe runs on CPU. It checks the original archive and member hashes, 20 image hashes, ordered slots and generator priors. A two-second bound and a 200,000-row cap are part of the historical interface.

```sh
python "$ART/source/lever/capture.py" spider_data.zip lever.zip
python "$ART/source/check_public.py" lever .
python "$ART/source/lever/score.py" --device mps
python "$ART/source/check_public.py" lever .
python "$ART/source/lever/tokens.py" . . lever-clock-input.jsonl
python "$ART/source/lever/clock.py" . timing
```

The first comparison checks execution classes and opacity flags. After `score.py`, the same comparison additionally reports fresh score-vector and winner agreement. The tokenizer stage recreates the 512-token truncated inputs, length-sorted batches and the 20-question clock seal. The historical singleton clock uses a resident model, MPS synchronization and an independent complete reference per question. Numeric differences on other devices require reporting the new reference and new bills.

### GradeSQL candidate scores

The [TACO-US pilot](new/gradesql/README.md) uses four Qwen2.5-Coder-1.5B-Instruct draws and GradeSQL’s 7B BIRD adapter. Separate acquisition code reconstructs the original schema shortlists and scores. The [Spider confirmation](new/gradesql-7b/README.md) uses eight original OmniSQL-7B candidates from the upstream prediction archive and the 7B Spider adapter. For both, only anonymous numeric decisions, fingerprints, code and acquisition instructions enter the reviewer package. The Spider source recipe pins the original ordered prediction member, Yale images, base model, adapter and native GradeSQL scoring routine. The confirmation includes an independent enumeration of possible winners and a stricter cross-text delivery test. [GradeSQL ranking code](https://github.com/sisinflab/GradeSQL/blob/9b59d6ca2f5944d22f6d375e097779163c99da21/src/test_time_scaling/test_time_scaling.py) · [GradeSQL Spider adapter](https://huggingface.co/sisinflab-ai/GradeSQL-7B-ORM-Spider/tree/dd120fed388875277e0a79d5061171ae438e28a3)

### External SQLite voting

Use a new directory and Python 3.14 with `sqlglot==30.31.0`. The original primary engine was SQLite 3.53.3. Fetch the TableQA files and both public submissions from their publishers. Spider2 uses range reads against the author-era archive. Checksum verification fails on substituted releases. In an empty directory, the default SQL pass measures outcomes for the 24 Spider2 and 4,080 two-submission TableQA pools. Source comparison also checks the original question selection and table-content clusters.

```sh
python "$ART/source/external/frame.py"
python "$ART/source/external/experiment.py"
python "$ART/source/check_public.py" external .
```

For the additional 32 eight-draw pools, start from another fresh acquisition. Run the original generation and validate all 256 SQL and completion fingerprints before processing the resulting 4,136 pools. A compatible worker needs the same MLX stack and Flash checkpoint specified above.

```sh
python "$ART/source/external/frame.py"
python "$ART/source/external/generator.py" plan
python "$ART/source/external/generator.py" generate --model "$FLASH" --helpers "$ART/source/external/sampling"
python "$ART/source/external/experiment.py" --clock
python "$ART/source/check_public.py" external .
```

`--clock` adds ten real services per question/cache/target. It can take substantially longer than the offline path. Start with an empty measurement ledger for a new clock. The eight-draw rows are independently analyzable from the shipped slot classes even if regeneration yields different SQL.

## Checks, limits and submission access

The default offline command reconstructs 99,558 historical paired bills from recorded evidence and runs the follow-up checks. Its public-candidate subset reconstructs 98,182 paired bills, including the 85-execution Spider voting difference, the 610-score LEVER difference and equal prepaid minima for the two published Flash candidate panels (239 and 128 scores). Neither mode launches model inference.

The SQL-level procedures above start from publisher inputs or a hash-matched generated pool. In the separate 32-question TableQA voting panel, we matched all 256 retained SQL strings and all 256 completions to the original slot hashes. Fresh execution also matched the published completion status, column widths, row counts and native and complete-result groupings on every question. The released observations support policy replay even when the original generated strings cannot be recovered. The 160-question CUDA TableQA extension has its own generation and scoring instructions.

## Fixed source-order proposition

The original proof and numerical audit were recorded at `228a83e2f41103bf079e1429a46066144a383dd8`, after the 120 GradeSQL-Spider requests were scored. The proof is included at `math/SOURCE_ORDER.md`. The checker reuses the previously distributed ledger and paired bills in `new/gradesql-7b/evidence/` and reads no external source. It tests 75 equality patterns for one through five distinct scoring keys, including ties, and rechecks the four empirical table rows against the original prefix costs.

## External BIRD purchase order

The [BIRD module](new/bird-purchase-order/README.md) packages the final numerical release from `ad9a5cc68798ee561da25a957380711586f0a2b9`. Its [enrollment record](new/bird-purchase-order/ROSTER.md) pins the eight ordered OmniSQL-7B draws, each source image, the prompt, base model, tokenizer and verifier adapter. [Source staging and model acquisition](new/bird-purchase-order/REPRODUCE.md) are separate from the offline review. The latter uses only derived numerical observations, accession identifiers and hashes. BIRD announced CC BY-SA 4.0 for its benchmark data on April 27, 2024. We distribute no source databases, question text, candidate SQL or model weights from this panel. [BIRD release terms](https://bird-bench.github.io/) · [OmniSQL predictions](https://github.com/RUCKBReasoning/OmniSQL/tree/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results)

## Retrospective position controls on BIRD

The [position-control module](new/bird-position/README.md) uses the preceding numeric records verbatim. Two certificate implementations check 914 and 414 possible promotions for observed and guarded rows, respectively. The outputs include rational expected bills, paired database intervals, the leave-one-database-out contrasts and every triggered question's bill for each promotion. No additional inference enters this comparison.

## LEVER starting from published previews

The [cache-purchase trial](new/lever-cache-purchase/README.md) ships the two physical RTX 3070 replicates, independent same-device exhaustive reference, frozen rules, purchase and delivery replayer, and the original acquisition scripts. It reuses the 100 existing requests in the adjacent 5080 module. NumPy is needed only for the included LEVER purchase-trial analysis in the combined offline run. The [fresh-clock recipe](new/lever-cache-purchase/REPRODUCE.md) identifies all eight companion files and the original noncommercial LEVER release and Spider inputs. For the two short-preview examples, `short_previews.py` reads the pinned LEVER ZIP, matches the publisher strings to the timed slot fingerprints and recounts the successful one-row integer-zero previews and distinct headings. The offline run verifies the error-candidate bounds and measured contributions from the archived paid scores and clocks.

The [BIRD execution-vote transfer](new/bird-vote-transfer/README.md) uses the same 1,534 question/evidence arrivals and original database image hashes as the BIRD score-order census. Its numerical tape distinguishes native vote groups, complete delivered results and delivered texts. The [acquisition recipe](new/bird-vote-transfer/source/ACQUIRE.md) combines pinned upstream files with two included earlier arrays of per-slot fingerprints, work counts and statuses. The [comparison protocol](new/bird-vote-transfer/PROTOCOL.md) specifies the transported Spider interface and the publisher-native output audit.

The [five-slot Spider comparison](new/dpc-cross-generator/README.md) uses the Qwen2.5-Coder-7B-Instruct candidate file from the DPC release and the first five entries of each OmniSQL-7B sampling list. Both sources are identified above. See the [frozen protocol](new/dpc-cross-generator/PROTOCOL.md) for the ordering, delivery and billing rules.
