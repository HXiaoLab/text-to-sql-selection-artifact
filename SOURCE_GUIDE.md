# Sources and comparison units

For a CPU replay, use the seven observation files included here. [Record formats](DATA.md) defines every field. For optional source checks or new acquisition, see [acquisition](acquisition/README.md). The [file pins](acquisition/pins.json) specify the bytes used to prepare prompts. All source choices below precede the new judgments.

## Candidate lists

| Source | Draws per question | Lists | Distinct candidates within lists | Unordered pairs |
|---|---:|---:|---:|---:|
| DPC, original | 5 | 132 | 605 | 1,129 |
| DPC, new | 5 | 368 | 1,646 | 3,009 |
| OmniSQL, first five | 5 | 1,534 | 5,845 | 9,436 |
| OmniSQL, all | 8 | 1,534 | 8,458 | 22,568 |

DPC uses [the Qwen2.5-Coder-7B-Instruct release](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_BIRD_Mini_Dev.json) and [BIRD Mini-Dev SQLite annotations](https://huggingface.co/datasets/birdsql/bird_mini_dev/tree/5b256b5a9c17478f06ed6912612e9a14d17065c8/archive/bird_mini_dev_2025-07-04/data). The original 132 lists use the twelve smallest SHA-256 values of `bird-native-v1|database|question_id` within each database, with each field replaced by its value. The 368 new lists are the remainder. Only the original 132 are timed in the pairwise service study.

OmniSQL uses the [authors' prediction archive](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results/README.md) and [BIRD Dev 20240627](https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip). We take `pred_sqls` in file order from the OmniSQL-7B BIRD Dev sampling file. The five-draw comparison filters judgments on both endpoints. It requires no additional calls. DPC and OmniSQL overlap on 500 question identifiers and all 11 databases. Four shared identifiers have different question wording.

Each list retains the first occurrence of each byte-identical UTF-8 SQL statement, its digest and the original draw positions. Two directions per unordered pair give 53,412 observations per judge. The four judges use the same candidate lists.

## Rows for scheduling

Result groups use Dev observations. Each unsuccessful or skipped candidate gets a separate group. Eligible results preserve width, multiplicities, types and row order. The two acquisition paths have different execution limits, so comparisons of orders pair requests within a collection.

- The [original DPC observations](https://github.com/HXiaoLab/text-to-sql-selection-artifact/blob/0916ef494816b9df3a88cf4065000eb04326e9d0/source/snapshots/full-dev.json.gz) cover 132 lists. For the other 368, the same [read-only routine](https://github.com/HXiaoLab/text-to-sql-selection-artifact/blob/0916ef494816b9df3a88cf4065000eb04326e9d0/source/snapshots/rebuild.py) ran on the pinned Dev images using CPython 3.12.2 and SQLite 3.46.0. Its `full_result` checks volatility and unordered LIMIT and uses limits of two seconds and 200,000 rows. Among 1,646 candidates, 1,217 succeeded, 396 had errors, 25 failed the volatility screen, six had unordered LIMIT and two reached a limit. The two capped observations were candidate indices 2 and 3 on questions 587 and 1124, respectively.
- OmniSQL reuses the [archived capture and its acquisition rules](https://github.com/HXiaoLab/text-to-sql-selection-artifact/blob/0916ef494816b9df3a88cf4065000eb04326e9d0/source/bird/ACQUIRE.md). Of 8,458 distinct candidates, 8,154 returned results and 304 were unsuccessful. Pairwise selection includes all of them. GradeSQL keeps the highest available result category for each list. This leaves 7,895 distinct verifier inputs.

## Accuracy is a separate join

The reference test compares sets of rows. DPC uses Mini-Dev labels and OmniSQL uses Dev labels. Question 701 has an unscorable reference on each panel and stays in the workload. The [label audit](acquisition/verify_labels.py) matches all original draw hashes and all 10,709 distinct candidate positions against four pinned files in the [preceding release](https://github.com/HXiaoLab/text-to-sql-selection-artifact/tree/0916ef494816b9df3a88cf4065000eb04326e9d0). It also reconstructs the 1,666 Dev groupings found in that release and checks the auxiliary Mini-Dev groups. The 368 new DPC Dev groupings appear in this release as observed inputs. The [read-only DPC audit](acquisition/dpc_groups.py) supports an independent check on the original images.

## SQL structure

The syntax counts come from SQLGlot 30.37.0 in SQLite mode. [The optional source audit](acquisition/sql_counts.py) verifies every SQL digest against the recorded lists before extracting counts. The paper describes differences in three types of syntax nodes. Equal counts may hide other changes. The individual texts stay in the original provider files.

## Model sources and use

[Model revisions and file hashes](acquisition/runner/models.json) cover the Qwen2.5-Coder-Instruct 7B, 14B and 32B judges, Microsoft Phi-4, OmniSQL-7B and the GradeSQL-7B-ORM-Spider adapter. The [protocol](acquisition/runner/PROTOCOL.md) documents the roles of the earlier observations, the comparisons and the acquisition schedule. The auxiliary 14B reference labels correspond to the earlier release's recorded 14B decisions.

The [BIRD benchmark](https://bird-bench.github.io/) and [Mini-Dev card](https://huggingface.co/datasets/birdsql/bird_mini_dev) identify [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Follow the applicable terms for the underlying databases, predictions, weights and any privately reconstructed inputs. Obtain the generator outputs from their authors. No prediction archive, model, SQL text, prompts, database rows or model token sequences are included. The DPC software license is reproduced below.

## DPC software license

```
MIT License

Copyright (c) 2026 DPC Authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
