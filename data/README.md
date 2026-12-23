# Data for the selection experiments

The [CPU replay](../README.md#reproduce-the-results) uses candidate IDs, result groups, judgments and timings. See the [experiment guide](../acquisition/README.md) for the original questions, SQL, databases and model weights.

Compare result IDs only within the same question, run and database copy. Statements with the same result ID returned the same rows. Different runs assign IDs independently.

## Selection

### BIRD candidates

[DPC](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_BIRD_Mini_Dev.json) supplies five draws for each of 500 [Mini-Dev](https://huggingface.co/datasets/birdsql/bird_mini_dev/tree/5b256b5a9c17478f06ed6912612e9a14d17065c8/archive/bird_mini_dev_2025-07-04/data) questions. We reserved 12 questions per database for the [repeatability check](selection/repeated.csv.gz). These were the questions with the lowest SHA-256 hashes of `bird-native-v1|database|question_id`. We ran exhaustive selection eight times in each of two processes. Of the remaining 368 lists, 343 had a successful execution.

[OmniSQL-7B](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results/README.md) supplies eight draws for each of 1,534 questions on [BIRD Dev](https://bird-bench.github.io/). At least one statement ran successfully on 1,528 questions. The two collections share 11 databases. Table 1 and the DPC analysis leave question 701 unscored for EX. Both retain it for call counts.

Each line of [bird.jsonl.gz](selection/bird.jsonl.gz) describes one list. The `draw` array maps each draw to a distinct SQL statement. The `groups` array gives its result group and `ex` records whether its answer matched the reference. For voting and pairwise selection, drop candidates with a `null` group before decoding `points`. Keep successful queries that returned no rows.

**Reading a judgment.** In Figure 3, OmniSQL question 837 has three distinct statements, A, B and C. The schema judge (`original`) recorded `122`. Read the digits in pair order AB, AC, BC. The first statement in each pair wins that many of the two calls, one for each prompt order. A and B split their calls, and each beats C twice.

### Complete lists

The [list reader](../CANDIDATES.md) joins the eligible portion of `bird.jsonl.gz` to [the copy results](selection/bird_copies.csv.gz). Each of the 175,576 recorded pair outcomes combines two calls. A tie does not identify which prompt order favored which statement. The records support new rules with these judges. A different judge needs its own predictions.

The copy file contains one row per question, image and statement, including a separate reference (`id = -1`). The original image is `original,0`. The families `deletion`, `repeat`, `record`, `tie`, `update` and `missing` each use partitions 0–4. They are separate changes to the original. DPC has no changed images.

| Field | Meaning |
| --- | --- |
| `qid`, `family`, `copy`, `id` | Dev question, change, partition and original statement ID |
| `state` | Execution status. An unavailable result has no class or match label. |
| `typed` | Equality class for ordered rows, including types and duplicates |
| `bag` | Equality class ignoring order but retaining types and multiplicity |
| `set_group` | Equality class for sets of rows, ignoring order and duplicates |
| `match` | 1 if the candidate and reference have the same `set_group` class, 0 if they differ. Blank for the reference itself or if either result is unavailable. |

Compare class numbers only within one question and image. In Python, `q.images[("tie", 2)][i]` reads the third tied-record copy for candidate `i`. The API keeps the original paper labels in `q.ex`, including `None` for question 701. The additional Dev execution for that question is available in `q.images[("original", 0)]`. The [rebuild instructions](../acquisition/README.md#complete-candidate-lists) describe the reference retries. The replacement samples in Section 6 retain their original rosters and execution budgets.

**Recover SQL locally.** Obtain the prediction files in the [experiment guide](../acquisition/README.md). Read the JSON arrays in their original order. For OmniSQL use `preds[q.qid]["pred_sqls"]` from `preds.json`. For DPC use `candidates[str(q.qid)]` from `candidates.json`. For either array `draws`, the statement for ID `i` is `list(dict.fromkeys(draws))[i]`. Deduplicate before filtering. Use `dev.json` or `annotations.json` from the matching panel for the question text.

### Scores and weights

The [selection rules](../replay/rules.py) use `all` for Copeland. Figure 4 varies the weight assigned to each statement.

| Key | Weight assigned to a statement |
| --- | --- |
| `unit` | 1 |
| `copies` | Number of times the generator drew this statement |
| `distinct` | Number of distinct statements that returned these rows |
| `draws` | Number of successful draws that returned these rows, counting repeats |

The [stopping tests](../replay/enumerate_stops.py) check the row and SQL stops against all ways to finish the comparisons on lists of up to four statements.

## Which statements can win

Table 1 uses each verifier's own rules for admitting candidates. Both stops use the same candidates and tie order within a rule.

### GradeSQL

[GradeSQL](../replay/verifiers.py#L11) scores only statements with nonempty results when any exist. Otherwise it uses successful empty results. If every execution fails, it keeps each distinct SQL statement separate so that two errors cannot count as agreement.

Six OmniSQL lists contain only failed executions. They account for 15 calls at each stop on the first pass. We include them in the cost and timing measurements for all 1,534 lists. For execution accuracy we use the same 1,527 questions as the pairwise rules.

Each [GradeSQL record](selection/grade.jsonl.gz) gives the question ID, pass, stopping rule, elapsed time in nanoseconds, selected statement and sequence of scores. The `grade` field in the BIRD file gives the priority and group for each candidate. Table 1 counts calls on the first pass. The timing comparison uses all four passes.

### LEVER

Ni et al. used Codex (`code-davinci-002`) to generate the Spider candidates in their [LEVER release](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data). We used their SQL and generator probabilities, ran the statements on Spider and scored them with the released verifier. The [LEVER records](selection/lever.jsonl.gz) cover 1,032 questions. The `slots` array holds the probabilities, SQL and result identifiers, and execution flags. Statements with identical verifier inputs share one score, as recorded in `tokens`.

The [row check](../replay/verifiers.py#L91) compares ordered rows and cell types, ignoring column names. It falls back to SQL identity for failed executions, volatile queries and queries with `LIMIT` but no `ORDER BY`. On nine lists all statements ran successfully and returned the same rows, but these checks kept the statements separate. Both stops took one score on each of these lists.

For Table 1, LEVER considers the highest generator score first. Section 6 gives priority to possible winners whose rows differ from the current leader's. The latter order led to 149 replacements, of which 139 had tests generated for the question.

## Models

A pairwise judge sees one of two prompts. The schema prompt gives the database schema and the evidence supplied with the question. The result prompt adds result sizes and up to 20 rows from each result. `q7` and `q14` use a different prompt on each source.

| Key | Judge in the paper | On OmniSQL | On DPC |
| --- | --- | --- | --- |
| `q7` | 7B | Result prompt | Schema prompt |
| `q14` | 14B | Result prompt | Schema prompt |
| `original` | 14B | Schema prompt | — |
| `q32` | 32B | — | Schema prompt |
| `phi` | Phi-4 | — | Schema prompt |
| `p14` | 14B Picker | Result prompt | — |
| `g9` | Gemma 2 9B Query Picker | Result prompt | — |
| `lora` | First 7B adapter | Result prompt | — |
| `s33817`, `s79343` | The other two 7B adapters | Result prompt | — |

In the copy results, `original` names the unchanged database instead. The links below identify the model revisions.

| Record | Model revision |
| --- | --- |
| q7 and adapter base | [Qwen/Qwen2.5-Coder-7B-Instruct at c03e6d35](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct/tree/c03e6d358207e414f1eca0bb1891e29f1db0e242) |
| q14, original and the new generator | [Qwen/Qwen2.5-Coder-14B-Instruct at aedcc2d4](https://huggingface.co/Qwen/Qwen2.5-Coder-14B-Instruct/tree/aedcc2d42b622764e023cf882b6652e646b95671) |
| q32 | [Qwen/Qwen2.5-Coder-32B-Instruct at 381fc969](https://huggingface.co/Qwen/Qwen2.5-Coder-32B-Instruct/tree/381fc969f78efac66bc87ff7ddeadb7e73c218a7) |
| phi | [microsoft/phi-4 at 2db69c1c](https://huggingface.co/microsoft/phi-4/tree/2db69c1c3e91a05d2c64a3185acfbaf36f744e25) |
| p14 | [MrezaPRZ/qwen-14B-picker at 55a4e557](https://huggingface.co/MrezaPRZ/qwen-14B-picker/tree/55a4e55734fb0ed6f31cba3c75c876165a1bb6f2) |
| g9 | [MrezaPRZ/gemma_9B_query_picker_expanded at c1aa9912](https://huggingface.co/MrezaPRZ/gemma_9B_query_picker_expanded/tree/c1aa99125aa72e5f472e5495d0f236583a9985ad) |
| GradeSQL base | [seeklhy/OmniSQL-7B at af4eed67](https://huggingface.co/seeklhy/OmniSQL-7B/tree/af4eed67f561bbeea555c017dae4b38b93bac2eb) |
| GradeSQL adapter | [sisinflab-ai/GradeSQL-7B-ORM-Spider at dd120fed](https://huggingface.co/sisinflab-ai/GradeSQL-7B-ORM-Spider/tree/dd120fed388875277e0a79d5061171ae438e28a3) |

The three LoRA adapters (`lora`, `s33817` and `s79343`) start from the same 7B model. We applied LoRA to the four attention projections with rank 16, scaling parameter 32 and zero dropout. The seeds change the initialization and the order of training examples. We used `lora` for timing.

From the [picker training split](https://huggingface.co/datasets/MrezaPRZ/picker_extended_dataset/tree/50f673747010a17244b96c990d5eb1f581811b1c) we excluded BIRD Dev databases, matching questions and the related football database. The training set has 4,227 pairs from 46 databases, each presented in both orders. The validation set has 609 pairs from five other databases.

## Timing and uncertainty

[requests.jsonl.gz](timing/requests.jsonl.gz) contains 8,036 records before filtering. A record groups the passes for one question and setting. Within a pass, `G` and `R` count calls through the row and SQL stops. The times `g_ns` and `r_ns` both start when selection begins. The [replay](../replay/paths.py) follows the candidate pairs and wins in `trace` to check the comparison order, both stops and the selected SQL.

| Key | Selection procedure |
| --- | --- |
| `rep` | Representative samples one statement per group and keeps it for the whole pass. Table 1 averages over the possible samples. |
| `upper` | Weighted Split starts with the statement whose score can reach the highest value. |
| `source` | Weighted Split follows the original candidate order. |
| `cop` | Copeland gives priority to statements with the fewest losses. |
| `batch` | The judge evaluates all cross-group pairs in one batch. |

For the new lists, the 14B generator produced eight draws per question at each temperature. Values 3 and 9 in `theta` stand for 0.3 and 0.9. The rules share the generation and execution times for a request. The batching, voting and resampling comparisons use BIRD at 0.9.

Figure 7 reports the A6000 runs. The replay reports the remaining 204 BIRD and 132 Spider questions on the RTX PRO 6000 separately. These counts precede filtering. The DPC and OmniSQL rows in Figure 6 use the devices listed in the [timing instructions](../acquisition/README.md#timed-requests).

We average repeated measurements for a question before drawing 10,000 [paired bootstrap samples](../replay/sampling.py). The main intervals resample questions within databases. Columns beginning with `db_` resample whole databases.

[Block IDs](selection/blocks.csv.gz) preserve the order of tied observations for accuracy. For Gemma, NumPy produced different draws on different CPU architectures. We saved the [integer counts](timing/counts.npz) for the affected block and its [random number generator state](timing/blocks.json). The replay checks the dimensions, row sums and checksum before using those counts. It rounds the estimates in `timing.csv` and `timed_accuracy.csv` to nine decimal places when writing the files.

## Tests on other instances

Figure 8 compares the preview with the final SQL. Both statements must finish on every database in the test. Table 2 asks which statement still matches the reference. It includes only pairs that both matched on the original database and have a scorable reference on every test.

Within each question and database copy, `id = -1` identifies the reference. The columns `typed`, `bag` and `ex` compare ordered rows with cell types, multisets and sets, respectively. The replay counts disagreements under each definition in `results/equivalence.csv`.

### BIRD

We [withheld rows](reuse/bird_deletion.csv.gz) and [added or changed data](reuse/bird_changes.csv.gz) in separate runs, each with its own execution on the original database. Each type of change uses five copies. The [deletion counts](reuse/deletions.csv) and [copy counts](reuse/copies.csv) give the affected rows or values.

In `results/finishing.csv`, the net change is the number of requests where only the final SQL matched the reference on every test minus the number where only the preview did. The `changed` column evaluates all 25 copies from `repeat`, `record`, `tie`, `update` and `missing` together. The same pair can diverge in more than one test, so adding those five columns would count some pairs more than once.

The original football database has 49 rows with missing parents in one table. The copy builder excludes those rows from inserts and checks every table for new foreign-key violations. The [audit](reuse/repair.csv) records the corrected runs for all 15 affected copies.

To make one copy, close the source database and choose a new output path. Keep the original filename because it determines how rows are assigned to copies.

```sh
python -B replay/copies.py /path/to/california_schools.sqlite test.sqlite repeat 0
```

The last two arguments select a test and a copy number from 0 to 4. Use `deletion` to withhold rows, `repeat` to duplicate rows, `record` to add records, `tie` to create ties, `update` to change values or `missing` to introduce nulls.

[Weighted Split](reuse/initial_split.csv) records the original and five withholding tests for the 55 previews replaced after the initial check. [Table and column IDs](reuse/reference_ids.csv.gz) cover the 292 Copeland replacements. The [school example](reuse/school.csv) gives the reference count and the counts returned by both statements.

### Spider

We used the [test databases](https://github.com/ramild/TestSuite/tree/bbbbfb1beb6a57da199b662b5f82543d01b60321) from [Osokin, Saparina and Yarullin](https://aclanthology.org/2023.findings-eacl.168/). The [index](reuse/images.jsonl.gz) maps each question to the tests for its schema and its own test cases.

We generated the [14B candidates](selection/spider.jsonl.gz) for §6 separately from the timed runs in §5. The [14B comparisons](reuse/spider_tests.csv.gz) use five tests per schema. The two Spider rows in `results/finishing.csv` use these same tests. The [LEVER comparisons](reuse/lever_tests.csv.gz) use tests generated for each question. The [kennel example](reuse/kennel.csv) in Figure 1 includes both sets. The [cutoff records](reuse/cutoff.csv) identify ties at the reference query's `LIMIT` in the shared tests.

See [LICENSE.md](../LICENSE.md) for data sources, licenses and attribution.
