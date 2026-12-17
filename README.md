# Same Rows or Same SQL? Early Stopping for Text-to-SQL Selection

[Download the review ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) · [Comparison plan](COMPARISONS.md) · [Score analysis](SCORING.md) · [Sources](SOURCE_GUIDE.md) · [Data dictionary](DATA.md) · [Acquisition](acquisition/README.md) · [Figures](figures/README.md)

The CPU replay answers three questions on BIRD. Which selection rules improve on voting among successful executions? How many calls does each rule need to preserve its SQL or rows? Which delayed comparisons account for the extra work on slow requests? The package includes observations, decision logic, reference outputs and the original measurement code. It contains no candidate SQL or model weights.

## Run from a clean checkout

Use the repository root or the ZIP's package directory. Check the distributed files with `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux. Use Python 3.12 with assertions enabled.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python3 run.py
```

The default destination is `results/`. Use `python3 run.py --output results-2` to repeat without overwriting it. Allow a few minutes. NumPy and pandas are the only replay dependencies. The program works offline after setup. It needs no GPU, server, database, credentials, model or external dataset. It replays [eight observation files](data) before checking [58 reference outputs](expected). The last message reports elapsed time. The reference files never enter a decision. The elapsed time is for local verification only.

## Find a result

All paths below are relative to the generated results directory. Small summaries are also available in [expected](expected) for inspection without Python.

| Manuscript | Files | What to inspect |
|---|---|---|
| Figure 1 and §2 | `paper/example.csv`, `diagnostics/check-work.csv` | The two orders on BIRD 837 and the work of the subset checks |
| Table 1 | `paper/design.tex`, `tables/accuracy.csv` | Draws, distinct SQL, mixed lists and EX denominators |
| Table 2 and §3 | `paper/rules.tex`, `diagnostics/rules.csv`, `diagnostics/orientation.csv` | Rule-specific costs, changes of winner and swaps when one candidate is correct |
| §§3.5 and 7.2 | `diagnostics/exchanges.csv`, `diagnostics/split-credit.csv` | Paired corrections, regressions, group sizes and votes tied at the top |
| §§3.5 and 5.2 | [Score analysis](SCORING.md), `diagnostics/scores.csv` | Separate the two scoring changes and locate the within-group calls needed to settle the rows |
| Additional checks | `diagnostics/ballots.csv`, `diagnostics/executable-pairs.csv`, `diagnostics/vote-length.csv`, `diagnostics/added-draws.csv` | Repeated draws, execution screens and paired changes from five to eight draws |
| Table 3 | `paper/calls.tex`, `diagnostics/orders.csv`, `diagnostics/random.csv` | Absolute costs under both requirements and all 64 random totals |
| §4.1 | `diagnostics/phases.csv`, `diagnostics/champions.csv`, `diagnostics/batches.csv` | Thresholds, verification work, winner losses and batch barriers |
| Figure 2 and §§4.2–4.4 | `paper/mixed.csv`, `diagnostics/contracts.csv`, `diagnostics/schedules.csv`, `diagnostics/minimum.csv` | Matched five- and eight-draw comparisons, calls between rivals and retrospective minima |
| Tables 4–5 | `paper/groups.tex`, `paper/switch.tex`, `diagnostics/groups.csv`, `diagnostics/prefixes.csv`, `diagnostics/switch.csv` | Signed changes by group count and the retrospective switch |
| Table 6 and Figure 3 | `paper/live.tex`, `paper/tail.csv`, `diagnostics/p99-paired.csv` | Separate intervals for mean and p99 contrasts and the original request rates |
| §6.2 | `tables/live-contrasts.csv`, `ledgers/attempts.csv`, `diagnostics/windows.csv` | Same-process comparisons, retries and upper bounds on check time |
| Table 7 and Figure 4 | `paper/exceed.tex`, `paper/delayed.csv`, `diagnostics/tails.csv` | Matched threshold crossings and DPC 219 |
| §6.5 and Figure 5 | `diagnostics/durations.csv`, `diagnostics/sensitivity.csv`, `paper/bygroups.csv` | Requests with extra pairs, recorded time and group-specific means |
| Table 8 | `paper/grade.tex`, `tables/grade.csv`, `tables/grade-sensitivity.csv` | Verifier entry and later stops, scores per pass and pooled timing |
| §8 | `diagnostics/substitutions.csv`, `diagnostics/processes.csv` | SQL structure and repeatability within and across server processes |
| Throughout | `paper/claims.json`, `diagnostics/accounting.json` | Values used in the prose and audit counts |

## Optional checks

```sh
python3 engine/test_controls.py
python3 -m pip install -r figures/requirements.txt
python3 figures/plot.py results/paper --output plots
```

The fixtures independently enumerate completions for small tournaments. Larger fixtures check batch dispatches. Plotting produces five vector PDFs and five PNGs. If you have the corresponding manuscript source, `python3 engine/paper.py results --verify /path/to/main.tex` checks all eight tables, row by row. The manuscript source is optional. See [figure notes](figures/README.md) for fonts and fallbacks.

## Interpretation

**Full** exhausts the selected rule. **R** preserves its exact SQL. **G** accepts that SQL or the same ordered, typed rows on the measured snapshot. Hold decisions fixed when checking equivalence. Live comparisons with an independently executed Full also include changes of judgment.

**Omit** skips pairs within result groups and gives no points for them. **Split** assigns equal points. **Cross** changes only the order of the original pairs and leaves the scoring rule intact. Representative tournaments and weighted scoring are adaptations evaluated with common observations. They do not measure the published systems' trained models.

The main comparisons use the 368 remaining DPC questions and 1,534 OmniSQL questions separately. All 500 DPC identifiers recur in OmniSQL. The original 132 DPC lists informed the hypotheses and supply the pairwise service measurements. Group-dependent switching uses observed strata. Its cost is measured only in replay. The pointwise verifier uses its own eligibility rule.

The [acquisition plan](acquisition/runner/PROTOCOL.md), [measurement notes](MEASUREMENTS.md), [mechanism checks](MECHANISMS.md) and [later comparison plan](COMPARISONS.md) distinguish measurement from retrospective analysis. The [preceding release](https://github.com/HXiaoLab/text-to-sql-selection-artifact/tree/5a73b5ebe9073dc0468ef1949f2834d90033faf9) uses the same eight observation files. See [licensing and attribution](LICENSE.md).
