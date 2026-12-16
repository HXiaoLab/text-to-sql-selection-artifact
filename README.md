# Same Rows or Same SQL? Early Stopping for Text-to-SQL Selection

[Download the review ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) · [Source data](SOURCE_GUIDE.md) · [Record formats](DATA.md) · [Acquisition](acquisition/README.md) · [Figure notes](figures/README.md)

This is the reproduction package for the PVLDB Experiment, Analysis & Benchmark manuscript. It replays a fixed all-pairs selector on BIRD and checks the response sequence for each measured request. It measures the calls needed to certify the winning SQL in hindsight and checks when a within-group comparison is needed to determine the rows. The live replay matches two adaptive orders to a separate exhaustive run. It identifies requests crossing the original p99 and checks whether the judge decisions agree.

## Reproduce the paper on a CPU

Unpack the ZIP and enter its `package` directory, or use the repository root. The replay uses Python 3.12, NumPy and pandas. Once the dependencies are installed it works offline. No prompt files, SQL engine, model, GPU or credentials are needed.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B run.py --output results
```

Use a new or empty output directory. Keep Python assertions enabled. Allow a few minutes for a local replay. The script regenerates the measurements from the eight compressed files in [data](data), then checks the computed outputs against [expected](expected). The reference tables never supply inputs to selection. Each decision is reconstructed from the recorded judgments or scores. The offline replay recomputes the measured intervals from timestamps. It makes no new latency measurements.

| Manuscript | Recomputed under `results/` | What to check |
|---|---|---|
| Figure 1 | `paper/example.csv` | BIRD 837, 14B, one prompt order, all stops for the two fixed orders |
| Table 1 | `paper/design.tex`, `tables/accuracy.csv` | List overlap, execution accuracy, scored denominators and the first candidate |
| Table 2 and Figure 2 | `paper/calls.tex`, `paper/mixed.csv`, `diagnostics/contracts.csv` | Changes from a common Source R baseline and the matched five- and eight-draw totals |
| Section 2.3 | `diagnostics/check-work.csv`, `engine/possible.py`, `engine/flow.py` | Recorded stop positions, workload with no cache hits and an independent maximum-flow check |
| Section 4 | `tables/matrix-diagnostics.csv`, `diagnostics/schedules.csv` | Single-database omissions, all-success lists, calls involving the eventual winner and calls between rivals |
| Section 4.3 | `diagnostics/minimum.csv`, `diagnostic-rows/question-1236.csv` | Minimum calls to certify the winning SQL in hindsight, remaining work and losses on the opening pair |
| Table 3 and Figure 3 | `paper/live.tex`, `paper/tail.csv` | Mean selection latency including Losses under G, paired intervals, pooled p99 and rates |
| Section 5 | `tables/live-contrasts.csv`, `ledgers/attempts.csv`, `diagnostics/windows.csv` | Same-process comparisons, client admission and the upper bound on exposed checking time |
| Table 4 | `paper/groups.tex`, `diagnostics/groups.csv`, `diagnostics/prefixes.csv` | Distinct SQL, result groups, delayed within-group pairs and the same-question check |
| Table 5 and Figure 4 | `paper/exceed.tex`, `paper/delayed.csv`, `diagnostics/tails.csv` | Threshold crossings for matched G orders and the time line for question 219 |
| Section 6.4 | `diagnostics/durations.csv`, `diagnostics/sensitivity.csv`, `diagnostic-rows/blocks-with-entrants.csv` | Pair count and duration, sensitivity to the sample and upper bound on recorded queue time |
| Figure 5 | `paper/bygroups.csv`, `diagnostics/entry-live.csv`, `diagnostics/entry-replay.csv` | Observed requests split by the number of result groups known before the first call |
| Table 6 | `paper/grade.tex`, `tables/grade*.csv` | Verifier scores, checks at entry and after each score, per-pass counts and pooled timing |
| Section 8.1 | `diagnostics/substitutions.csv`, `diagnostic-rows/substitutions.csv` | Changes in join, DISTINCT and GROUP BY counts among same-result choices, including BIRD 9 |
| Sections 8.2–8.3 | `tables/live.csv`, `tables/repeat-drift.csv`, `diagnostics/split-credit.csv` | Independent Full calls and changes under split credit |
| Text throughout | `paper/claims.json`, `diagnostics/accounting.json` | Denominators, verifier accuracy, timings and within-list comparisons |

The [mechanism notes](MECHANISMS.md) explain the post hoc tests and where to find the individual rows. The calculations use observations collected before the explanatory analysis. The replay compares the complete set of candidate indices under the subset test and an independent maximum-flow implementation on the cross-group masks.

All 31 typeset rows can be compared directly with the manuscript source if available. Plotting is optional.

```sh
python engine/paper.py results --verify /path/to/main.tex
python -m pip install -r figures/requirements.txt
python figures/plot.py results/paper --output plots
```

To check the payload before editing it, run `shasum -a 256 -c SHA256SUMS` or `sha256sum -c SHA256SUMS` from the package root.

## How to read the records

**Full** compares every pair or scores every eligible verifier input. **R** requires exactly Full's SQL. **G** accepts the same SQL or the same complete eligible rows on the specified snapshot. Both guarantees condition on fixed judge decisions. The live records include separate calls to Full, so their SQL disagreement rates are reported separately.

**Source** and **Cross** use fixed evaluation orders. **Losses** favors the candidates with the fewest observed losses. **Cross+Losses** first favors pairs from different result groups and then uses Losses. The prompt order for a given pair is fixed independently of these choices.

The main replay compares 368 newly judged DPC lists and 1,534 OmniSQL lists. Pairwise timing uses the original 132 DPC lists. The 500 DPC question identifiers also occur in OmniSQL. The two collections and nested prefixes overlap. The pointwise GradeSQL control uses the same OmniSQL lists with its own eligibility rule.

## Scope and history

The [frozen plan](acquisition/runner/PROTOCOL.md) records what was known before acquisition. The original 132 lists informed the ordering hypotheses. The small-list minima follow that plan. Larger single-prompt minima use a count based on the winner’s losses. The breakdown of extra calls and the comparison of SQL syntax are retrospective. Completed timing blocks, retry counts and historical 14B records are preserved separately. See [the measurement notes](MEASUREMENTS.md).

The [preceding eight-page version](https://github.com/HXiaoLab/text-to-sql-selection-artifact/tree/de34c9a7d75492ba8a8b3570f67b229593067be0) contains the same decisions and arrival records. This version also exposes archived queue and prefill counter deltas and three counts from each successfully parsed SQL statement. The [previous release](https://github.com/HXiaoLab/text-to-sql-selection-artifact/tree/0916ef494816b9df3a88cf4065000eb04326e9d0) remains available for the earlier manuscript. This revision focuses on pairwise scheduling and the GradeSQL control.

See [licensing and attribution](LICENSE.md).
