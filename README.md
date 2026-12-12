# Same Rows or Same SQL? The Cost of Exact Reproduction in LLM Text-to-SQL Selection

[Download the reviewer ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) · [Tables](expected/) · [Figures](figures/README.md) · [Source guide](SOURCE_GUIDE.md) · [License](LICENSE.md)

This package reproduces the manuscript comparisons on fixed candidate lists. **Full** evaluates all eligible inputs. **R** preserves the SQL selected by Full. **G** preserves the rows on the same database snapshot. Voting compares bags unless order is required. Verifiers and judges compare typed row sequences. A failed execution permits only identical SQL. The work unit depends on the selector and can be a SQL execution, a verifier score or a judge call.

## Run the offline replay

Extract the ZIP or clone the repository. From its root, use Python 3.11 or later with NumPy and assertions enabled. Once NumPy is installed, the replay runs on CPU without network access, model weights or database downloads.

```sh
python3 -m pip install numpy
python3 run.py --output results
```

Choose a new or empty output directory. The runner verifies the input hashes, reconstructs stopping decisions, checks the figure inputs and compares all nine CSV exports with the [reference tables](expected/). The reference tables are used only after computation. Times come from recorded A100 service runs. The replay does not measure new inference latency.

## Check the two additional findings

The [analysis protocol](AUDIT_PROTOCOL.md) records the sample, checks and classification rules before these two analyses of existing data. The default command above runs both.

| Question | Output | Interpretation |
|---|---|---|
| Would stopping change a decision on the same judgments? | `results/a100/paired.json` and `paired-checks.csv` | [Replay both orders](a100/judges/README.md) on 6,336 Full observations from all eight rounds. R changes the SQL in 0 of 12,672 checks and G changes the result in 0 of 12,672. Independent calls can disagree, as Table 7 shows. |
| How often does keeping the rows change the SQL? | `results/changes/summary.json` and `pairs.csv` | [Reconstruct the GradeSQL decisions](changes/README.md) on 1,534 BIRD questions and tally the archived labels for all 211 substitutions. After token, tree and alias checks, 166 pairs still have different trees. This is a syntax check. Semantic differences require other evidence. |

To recompute the [syntax labels](changes/README.md#rebuild-the-labels-from-the-public-predictions), supply the pinned OmniSQL predictions. To collect new observations, start with the [input builder](source/rebuild/README.md), [SQLite accuracy checks](source/gold/README.md), [A100 instructions](acquisition/README.md) or [Flash generation and scoring](source/flash/inference/README.md). The [source guide](SOURCE_GUIDE.md) explains access restrictions and conditions for matching the archived inputs.

## Find a result

The files in `results/paper/` follow the revised manuscript numbering. The links below open the reference copies. Table 1 lists the study samples separately. Several samples overlap.

| Table | Comparison | Evidence |
|---|---|---|
| [1](expected/table-01-design.csv) | Study samples and initial result availability | [Candidate sources](SOURCE_GUIDE.md) |
| [2](expected/table-02-work.csv) | Full, R and G work at fixed evaluation order | [Stopping tests](policies/), [verifier scores](a100/quality/README.md), [knockout](a100/pairwise/README.md) |
| [3](expected/table-03-voting.csv) | Frequency first and position 1 first | [Voting replay](schedules/vote_replay.py) |
| [4](expected/table-04-copeland.csv) | Copeland calls in source order and cross-group first | [Frozen judgments](a100/judges/README.md) |
| [5](expected/table-05-latency.csv) | A100 latency with both prompt orders | [Paired service rounds](a100/judges/README.md) |
| [6](expected/table-06-accuracy.csv) | Execution accuracy on the same 132 BIRD questions | [Accuracy checks](a100/quality/README.md) |
| [7](expected/table-07-drift.csv) | Disagreements within and across rounds | [Service replay](a100/judges/replay.py) |
| [8](expected/table-08-intervals.csv) | Round and database intervals for R minus G latency | [Paired contrasts](paper_tables.py) |
| [9](expected/table-09-previews.csv) | Preview only, Capped and Eager | [SQLite](a100/pointwise/README.md), [PostgreSQL and DuckDB](a100/engines/README.md) |

- `results/checks/` contains entry counts, 240 service blocks, 36 paired contrasts and the comparisons between all 28 pairs of Full rounds per configuration. The 14B results include all eight rounds for each prompt protocol. The round and database intervals reflect different sources of variation.
- `results/a100/` contains the [five module reports](a100/README.md) and verified figure inputs. See `quality.json` for the 73 GradeSQL ordering cases and the 934-question subset. Use `--a100-only` for these reports without the table exports.
- `results/schedules/` contains question-level voting counts, the approximate stopping controls and independent checks. [Recorded inputs](tapes/) use local identifiers for SQL and results.
- `results/snapshot/summary.json` reports the [12 SQL pairs](snapshot/README.md), the 76 SQLite tests on 61 alternative database images and the targeted insertion of a NULL.

## Rebuild the figures

```sh
python3 -m pip install matplotlib
python3 figures/rebuild.py --data results/a100/plot-data.json --output plots
```

See the [six reference figures](figures/README.md) for the rendering environment and the optional `--strict` byte comparison. The numerical replay was tested with Python 3.13.0 and NumPy 2.5.5. The reference renderer used Matplotlib 3.10.1.

## Check or repackage the release

```sh
shasum -a 256 -c SHA256SUMS
python3 assemble.py ../reviewer-copy.zip
```

The packager includes the manifest and its listed files only. Choose a new archive name. With the revised manuscript source available separately, `python3 verify_tables.py /path/to/main.tex results` compares its 54 numerical rows in Tables 2–9 and the two additional findings with the replay. The [source guide](SOURCE_GUIDE.md) distinguishes public upstream inputs, author-held records and the observations required for offline reproduction.
