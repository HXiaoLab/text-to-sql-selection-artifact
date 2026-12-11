# Cost-Aware Early Stopping for LLM-Based Text-to-SQL Selection

This artifact compares two ways to reproduce a fixed exhaustive selector. **G** accepts an eligible query with the same positional result on the measured snapshot. **R** requires the exact SQL text exposed by that selector. Both can always deliver the original winner. The inputs, purchase order and tie rule stay fixed within each contract comparison.

## Quick start

Download the [reviewer ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) or clone this repository. Extract the archive and work from the directory containing `run.py`. Use Python 3.11 or newer with NumPy installed. Keep Python assertions enabled and choose a new or empty output directory.

```sh
python3 -m pip install numpy
python3 run.py --output results
```

The full replay runs offline on CPU. It checks the file hashes, reconstructs 99,558 historical paired bills, verifies the A100 service traces and rebuilds the current scheduling, WAN, approximation, result-shape and snapshot comparisons. It uses recorded scores, execution labels and durations. No credentials, model downloads, database servers or GPU are required.

For shorter checks, choose one of these commands.

```sh
python3 run.py --a100-only --output server-results
python3 run.py --measurement-panels-only --output panel-results
python3 run.py --upstream-candidates-only --output publisher-results
```

The first runs the three [A100 modules](a100/README.md). The second also checks voting order, WAN, approximation and result shapes. The third restricts historical replay to the 98,182 paired bills from publisher-released candidate pools.

## Evidence map

Paths in the last column are relative to the full replay output. Tables 1 and 2 define workloads and notation. Table 10 summarizes the comparisons below.

| Paper | Observations and code | Rebuilt evidence |
|---|---|---|
| §§2–3, Table 3 | [Vote, group and pointwise policies](policies), [numerical observations](measurements/README.md), [GradeSQL cohorts](new/gradesql-7b/README.md) | `replayed-bills.json`, `summary.json`, `gradesql-7b/`, `a100/pointwise.json` |
| §§3.2, 4.2, Table 4 | [7B, 14B and 32B pairwise judgments](a100/pairwise/README.md), pruning and match order | `a100/pairwise.json` → each model's `canonical` |
| §3.5, Table 5 | [Winning result shapes](measurements/appendices/README.md) | `appendices/result-shape/table-5.csv` |
| §4, Table 6 | [12 voting panels](measurements/systems/vote-order.csv), [BIRD transfer](new/bird-vote-transfer/README.md), [five draws](new/dpc-cross-generator/README.md) | `systems/schedules/vote-summary.csv`, `bird-vote-transfer/`, `dpc-cross-generator/` |
| §4.3 and A.1 | [Frozen BIRD order](new/bird-purchase-order/README.md) and [position controls](new/bird-position/README.md) | `bird-purchase-order/`, `bird-position/` |
| §§5.1–5.2, Fig. 4, Fig. 5(a), Table 7 | [A100 batching and SQLite](a100/pointwise/README.md), [co-located PostgreSQL and DuckDB](a100/engines/README.md) | `a100/pointwise.json` → `batch`, `cache`, `prepaid`. `a100/engines.json` includes routing and paired intervals. |
| §5.3, Fig. 5(b), Table 8 | [Remote SQLite and the local M3 Pro MPS verifier](measurements/systems/README.md) | `systems/wan/pooled.json`, `systems/wan/cluster/paired.csv`, `systems/wan/component/` |
| §§6.1–6.2, Fig. 6(a), Table 9 | [A100 live generation](a100/pointwise/README.md) and [vLLM serving](a100/pairwise/README.md) | `a100/pointwise.json` → `generation`, `open_loop`. `a100/pairwise.json` → `online`, including per-pass clocks and judgment drift. |
| §6.2, Appendix A | [SQL substitutions, alternate images, NULL witness and DuckDB](new/snapshot-audit/README.md) | `snapshot-audit/summary.json` |
| §6.3, Fig. 6(b) | [Exact versus approximate stopping](measurements/systems/README.md) | `systems/schedules/approx-summary.csv`, `approx-folds.csv` and `approx-questions.csv.gz` in the same directory |
| §7, external votes | [Spider 2.0-Lite](new/spider2-extension), [TableQA](new/tableqa-extension), [DuSQL](new/third-vote) | `spider2-extension/`, `tableqa-extension/`, `third-vote/` |

## What was measured

* The A100 release contains the pointwise, native-engine and live judge evidence used for the current paper. The WAN comparison is a separate MPS and remote SQLite measurement. Its inference and RPC times are never pooled with A100 clocks. Earlier consumer-GPU timing sweeps, scaled database views and retired scheduling pilots are excluded.
* Historical pool coverage differs from fresh forward checks. The 540 Flash-SQLite questions are archival. The A100 check covers four multi-group Flash pools. Of 540 cold Flash frontiers, 488 were solved and 52 remained bounded. The A100 LEVER check covers all 1,032 pools. The BIRD GradeSQL ordering study uses its own archived scores and [prespecified exposure strata](new/bird-purchase-order/ROSTER.md).
* The public inputs contain numerical decisions and identifiers. The [source guide](SOURCE_GUIDE.md) covers original SQL, source revisions, licenses and further reconstruction. The 28 Luthor and 32 historical TableQA resampling pools have hashes and replay evidence. Their original generated candidate strings are excluded. Reproducing fresh model judgments or hardware clocks requires the upstream data and matching serving conditions.

## Figures and integrity

Figures 1–3 illustrate the contracts. Figures 4–6 use the frozen display data in [figures](figures/figure-data). The separate numerical replay above checks the underlying comparisons. For figure export install Matplotlib and the system utility `rsvg-convert` from librsvg.

```sh
python3 figures/rebuild.py --output plots
(cd plots && shasum -a 256 -c ../figures/expected-pdfs.sha256)
```

The six PDF hashes were checked with Matplotlib 3.10.1 and librsvg 2.54.4. Different fonts and renderer versions can change PDF bytes. To verify the numerical package separately and rebuild the portable archive from the manifest, run

```sh
shasum -a 256 -c SHA256SUMS
python3 assemble.py ../reviewer-copy.zip
```

Original software is under MIT. Original prose and independent measurements use CC BY 4.0. Upstream terms, including the LEVER noncommercial terms, remain applicable. See [LICENSE.md](LICENSE.md).
