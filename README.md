# Same Rows or Same SQL? The Cost of Preserving a Text-to-SQL Selector's Choice

[Download the reviewer ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) · [Tables](expected/) · [Figures](figures/README.md) · [Source guide](SOURCE_GUIDE.md) · [License](LICENSE.md)

This package reproduces the manuscript comparisons on fixed candidate lists. **Full** evaluates all eligible inputs. **R** preserves the SQL selected by Full. **G** preserves the rows on the same database snapshot. Voting compares bags unless order is required. Verifiers and judges compare typed row sequences. A failed execution permits only identical SQL. The work unit depends on the selector and can be a SQL execution, a verifier score or a judge call.

## Run the offline replay

Extract the ZIP or clone the repository. From its root, use Python 3.11 or later with NumPy and assertions enabled. Once NumPy is installed, the replay runs on CPU without network access, model weights or database downloads.

```sh
python3 -m pip install numpy
python3 run.py --output results
```

Choose a new or empty output directory. The runner verifies the input hashes, reconstructs stopping decisions, checks the figure inputs and compares all twelve CSV exports with the [reference tables](expected/). The reference tables are used only after computation. Times come from recorded A100 service runs. The replay does not measure new inference latency.

## Required evidence and evaluation order

The [protocol](EVIDENCE_PROTOCOL.md) identifies which comparisons were known before this analysis. The [minimum certificate guide](workloads/evidence.md) explains the hindsight calculation, two adaptive policies, an independent matching check and the four-candidate example in Figure 2.

- Start with [Table 5](expected/table-05-copeland.csv) for fixed orders and [Table 6](expected/table-06-evidence.csv) for minimum calls and adaptive orders. On all six frozen configurations, ranking by fewest observed losses cuts calls for both contracts relative to the corresponding fixed orders. Giving priority to cross-group pairs still raises total R and lowers total G calls. Only the fixed orders have service measurements.
- A reversal of total calls can occur even when most lists admit a common order attaining both minima in hindsight. At 32B with both prompt orders, 17 of 67 mixed lists show the two changes individually and 16 have incompatible minima. Six lists have both properties. The intersection is exploratory.
- The six CSV files under `results/evidence/` include the [other candidate lists](workloads/exposure.md) and the earlier fixed controls. On unjudged lists the replay checks whether two schedules differ. It cannot infer the number of calls saved.

## Check what drives the comparisons

The [follow-up protocol](BOUNDARY_PROTOCOL.md) records which patterns we had already seen. These retrospective checks reuse the original lists and service runs. The default command writes twelve CSV files to `results/boundaries/` and runs an in-memory SQLite regression.

- [Cold voting](source/omni/ORDER.md) groups votes by sets of rows. The delivery check preserves duplicates and requires row order when a candidate has an ordering clause. The regression covers comments between the two keywords in `ORDER BY`. The separate audit against the upstream predictions found no changes to the 12,269 recorded list flags in Table 4.
- The [Table 9 delivery-group vote](source/snapshots/README.md) ranks successful Mini-Dev executions first, then uses draw counts within Full Dev result groups and breaks ties by source order. Reconstructing groups on Mini-Dev changes two of 132 partitions. Both snapshots give the same 60 lists with every candidate successful.
- [Copeland controls](workloads/orders.md) compare 20 fixed orders, identify which questions change in both directions and report the all-success subset separately. Awarding each candidate one win per same-group pair at entry changes the dual-prompt scoring rule. Under this rule Full uses 690 fewer calls and selects a different SQL on 19–22 of 132 lists per judge size. The result group changes on 2–4 lists.
- [GradeSQL scores and service timing](workloads/boundaries.md) trace each early R stop to a singleton or a score of one, recover the order of all 240 service blocks and check how the 36 mean contrasts change when omitting each matched pair of rounds.

## Read the workload analysis

The [workload protocol](STRUCTURE_PROTOCOL.md) covers the three reports under `results/workloads/`. It identifies the results already known when we planned the breakdowns. All measurements come from the same original samples.

- [GradeSQL](workloads/grade.md) partitions BIRD lists by the eligible candidates and result groups visible at entry. See `grade.csv` for work and the number of questions with a strict R–G gap.
- [Copeland](workloads/copeland.md) repeats both schedules on the original frozen comparisons and each of eight complete Full rounds. Only mixed lists can change order. The reversal in total calls holds in all 48 round comparisons and all 66 single-database omissions. Individual questions can favor different schedules. The offline check includes an [integral flow test](a100/judges/flow.py).
- [Latency](workloads/latency.md) uses scheduled arrivals and actual dispatches. The two mean changes have the same directions as the replay in 47 of 48 paired rounds. For pooled p50, p95 and p99 see `latency-arms.csv`. For the timing components and all eight deletion estimates per contrast see `latency-contrasts.csv`.

## Check the delivered SQL and rows

The [earlier protocol](AUDIT_PROTOCOL.md) records the sample, checks and classification rules before these two analyses of existing data. The default command above runs both.

| Question | Output | Interpretation |
|---|---|---|
| Would stopping change a decision on the same judgments? | `results/a100/paired.json` and `paired-checks.csv` | [Replay both orders](a100/judges/README.md) on 6,336 Full observations from all eight rounds. R changes the SQL in 0 of 12,672 checks and G changes the result in 0 of 12,672. Independent calls can disagree, as Table 10 shows. |
| How often does keeping the rows change the SQL? | `results/changes/summary.json` and `pairs.csv` | [Reconstruct the GradeSQL decisions](changes/README.md) on 1,534 BIRD questions and tally the archived labels for all 211 substitutions. After token, tree and alias checks, 166 pairs still have different trees. This is a syntax check. Semantic differences require other evidence. |

To recompute the [syntax labels](changes/README.md#rebuild-the-labels-from-the-public-predictions), supply the pinned OmniSQL predictions. To collect new observations, start with the [input builder](source/rebuild/README.md), [SQLite accuracy checks](source/gold/README.md), [A100 instructions](acquisition/README.md) or [Flash generation and scoring](source/flash/inference/README.md). The [source guide](SOURCE_GUIDE.md) explains access restrictions and conditions for matching the archived inputs.

## Find a result

The files in `results/paper/` follow the revised manuscript numbering. The links below open the reference copies. Table 1 lists the study samples separately. Several samples overlap.

| Table | Comparison | Evidence |
|---|---|---|
| [1](expected/table-01-design.csv) | Study samples and initial result availability | [Candidate sources](SOURCE_GUIDE.md) |
| [2](expected/table-02-work.csv) | Full, R and G work at fixed evaluation order | [Stopping tests](policies/), [verifier scores](a100/quality/README.md), [knockout](a100/pairwise/README.md) |
| [3](expected/table-03-structure.csv) | Work by candidate structure | [GradeSQL](workloads/grade.md) and [Copeland](workloads/copeland.md) |
| [4](expected/table-04-voting.csv) | Frequency first and position 1 first | [Voting replay](schedules/vote_replay.py) |
| [5](expected/table-05-copeland.csv) | Frozen calls, ranges by round and by omitted database | [Judgments](a100/judges/README.md) and [order checks](workloads/copeland.md) |
| [6](expected/table-06-evidence.csv) | Minimum calls, adaptive orders and conflicts on mixed lists | [Evidence and schedules](workloads/evidence.md) |
| [7](expected/table-07-latency.csv) | A100 mean latency with both prompt orders | [Paired service rounds](a100/judges/README.md) |
| [8](expected/table-08-tails.csv) | Latency percentiles and mean savings after omitting each round | [Service analysis](workloads/latency.md) |
| [9](expected/table-09-accuracy.csv) | Execution accuracy on Mini-Dev, including the delivery-group vote | [Accuracy checks](a100/quality/README.md) |
| [10](expected/table-10-drift.csv) | Disagreements between separate invocations | [Service replay](a100/judges/replay.py) |
| [11](expected/table-11-intervals.csv) | Round and database intervals for R minus G latency | [Paired contrasts](paper_tables.py) |
| [12](expected/table-12-previews.csv) | Preview only, Capped and Eager | [SQLite](a100/pointwise/README.md), [PostgreSQL and DuckDB](a100/engines/README.md) |

- `results/checks/` contains entry counts, 240 service blocks, 36 paired contrasts and the comparisons between all 28 pairs of Full rounds per configuration. The 14B results include all eight rounds for each prompt protocol. The round and database intervals reflect different sources of variation.
- `results/a100/` contains the [five module reports](a100/README.md) and verified figure inputs. See `quality.json` for the 73 GradeSQL ordering cases and the 934-question subset. Use `--a100-only` for these reports without the table exports.
- `results/schedules/` contains question-level voting counts, the approximate stopping controls and independent checks. [Recorded inputs](tapes/) use local identifiers for SQL and results.
- `results/snapshot/summary.json` reports the [12 SQL pairs](snapshot/README.md), the 76 SQLite tests on 61 alternative database images and the targeted insertion of a NULL.

## Rebuild the figures

```sh
python3 -m pip install matplotlib
python3 figures/rebuild.py --data results/a100/plot-data.json --output plots
```

See the [seven reference figures](figures/README.md) for the rendering environment and the optional `--strict` byte comparison. The numerical replay was tested with Python 3.13.0 and NumPy 2.5.5. The reference renderer used Matplotlib 3.10.1.

## Check or repackage the release

```sh
shasum -a 256 -c SHA256SUMS
python3 assemble.py ../reviewer-copy.zip
```

The packager includes the manifest and its listed files only. Choose a new archive name. With the revised manuscript source available separately, `python3 verify_tables.py /path/to/main.tex results` compares its 76 data rows in Tables 2–12 and checks the new evidence results and the two Section 7 findings with the replay. The [source guide](SOURCE_GUIDE.md) distinguishes public upstream inputs, author-held records and the observations required for offline reproduction.
