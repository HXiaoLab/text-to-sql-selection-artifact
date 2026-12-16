# Same Rows or Same SQL? Early Stopping for Text-to-SQL Selection

[Download the review ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) · [Source data](SOURCE_GUIDE.md) · [Record formats](DATA.md) · [Acquisition](acquisition/README.md) · [Figure notes](figures/README.md)

This is the reproduction package for the PVLDB Experiment, Analysis & Benchmark manuscript. It replays a fixed all-pairs selector on BIRD and checks the response sequence for each measured request. The first control in the paper is simply returning the first candidate. It outperforms the exhaustive judges on the eight-draw OmniSQL lists.

## Reproduce the paper on a CPU

Unpack the ZIP and enter its `package` directory, or use the repository root. The replay uses Python 3.12, NumPy and pandas. Once the dependencies are installed it works offline. No prompt files, SQL engine, model, GPU or credentials are needed.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B run.py --output results
```

Use a new or empty output directory. Keep Python assertions enabled. A local run takes about a minute. The script regenerates the measurements from the six compressed records in [data](data), then checks the computed outputs against [expected](expected). The reference tables never supply inputs to selection. Each decision is reconstructed from the recorded judgments or scores. The offline replay recomputes the measured intervals from timestamps. It makes no new latency measurements.

| Manuscript | Recomputed under `results/` | What to check |
|---|---|---|
| Figure 1 | `paper/example.csv` | BIRD 837, 14B, one prompt order, all stops for the two fixed orders |
| Table 1 | `paper/design.tex`, `tables/accuracy.csv` | List overlap, execution accuracy, scored denominators and the first candidate |
| Table 2 and Figure 2 | `paper/calls.tex`, `paper/mixed.csv` | Call differences, savings under each contract, mixed OmniSQL lists |
| Section 4 | `tables/matrix-diagnostics.csv` | One-database omissions, all-success lists and the exploratory split by distinct candidates |
| Table 3 and Figure 3 | `paper/live.tex`, `paper/tail.csv` | Mean latency, matched intervals, p99 and the effect of adding cross-group priority |
| Section 5 | `tables/live-contrasts.csv`, `ledgers/attempts.csv` | Same-process and first-attempt comparisons, block order, client wait |
| Table 4 | `paper/grade.tex`, `tables/grade*.csv` | Entry and repeated checks, per-pass score counts and pooled timing |
| Section 7 | `tables/live.csv`, `tables/repeat-drift.csv`, `tables/matrix.csv` | Independent Full calls, changes under split credit |
| Text throughout | `paper/claims.json` | Denominators, extrema and within-list comparisons |

All 24 typeset rows can be compared directly to the manuscript source if available. Plotting is optional.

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

The [frozen plan](acquisition/runner/PROTOCOL.md) records what was known before acquisition. The original 132 lists informed the ordering hypotheses. Offline evidence minima were a diagnostic in that plan. They are outside the revised paper. Completed timing blocks, retry counts and historical 14B records are preserved separately. See [the measurement notes](MEASUREMENTS.md).

The [previous release](https://github.com/HXiaoLab/text-to-sql-selection-artifact/tree/0916ef494816b9df3a88cf4065000eb04326e9d0) remains available for the earlier manuscript. This revision focuses on pairwise scheduling and the GradeSQL control.

See [licensing and attribution](LICENSE.md).
