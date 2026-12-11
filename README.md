# Same Rows or Same SQL? The Price of Exact Reproduction in LLM Text-to-SQL Selection

This repository reproduces four findings about replacing an exhaustive text-to-SQL selector. **G** may return another query with the same eligible positional result on the fixed snapshot. **R** must return the reference SQL string. Both can always return the original winner. Each comparison holds the pool and selector fixed and changes either the contract or the schedule.

[Download the self-contained reviewer ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) · [A100 measurements](a100/README.md) · [Source data and licenses](SOURCE_GUIDE.md) · [Figures](figures/README.md)

## Reproduce on CPU

Extract the ZIP or clone this repository. Start beside `run.py` with Python 3.11 or later, NumPy, assertions enabled and an empty output directory. The replay reads local numerical records. It needs no GPU, model weights, network access or database server.

```sh
python3 -m pip install numpy
python3 run.py --output results
```

Open `results/paper/` first. It contains one CSV per numerical table (Tables 2–9) and `round-sensitivity.csv`. Table 1 describes the study design. The full run checks hashes, replays 99,558 historical paired bills, verifies the A100 service decisions and rebuilds the accuracy, voting, network, approximation and snapshot comparisons. It recomputes the inputs for Figures 3–6 from the numerical ledgers. Figures 1–2 are worked examples.

For a shorter check, run **one** of the following with a new destination.

```sh
python3 run.py --a100-only --output server-results
python3 run.py --measurement-panels-only --output panel-results
python3 run.py --upstream-candidates-only --output publisher-results
```

The first verifies the A100 evidence, associated controls, execution labels and figure inputs. The second adds voting schedules, remote SQLite, approximate stopping and result shapes. The third rebuilds the 98,182 historical paired bills based on publisher-released candidate pools. Only the full command assembles all paper tables.

## Evidence map

Paths below are relative to `results/`. Numerical tables keep the unrounded data used for display wherever available. A charged direction in a pairwise tournament is one judgment. Two directions cost two calls even if issued together.

| Finding or check | Paper | Code and evidence | Where to look |
|---|---|---|---|
| 1. The representative determines the extra work | §§2–3.2, Tables 1–2, Figures 1–2 | [Historical bills](measurements/README.md), [fixed judgments and pruning](a100/judges/README.md), [knockout](a100/pairwise/README.md) | `paper/table-02-work.csv`, `a100/judges.json` → `frozen.judges` |
| 2. A result can be certain before scoring starts | §3.3, Figure 3 | [GradeSQL, LEVER and gold labels](a100/quality/README.md), [winning shapes](measurements/appendices/README.md) | `a100/quality.json` → `GradeSQL.costs`, `appendices/result-shape/by-shape.csv` |
| 3. The contract can reverse the preferred order | §4, Tables 3–4, Figure 4 | [Voting orders](measurements/systems/README.md), [BIRD rule](new/bird-purchase-order/README.md), [position control](new/bird-position/README.md), [one- and two-direction Copeland](a100/judges/README.md) | `paper/table-03-voting.csv`, `paper/table-04-copeland.csv`, `a100/judges.json` → `live.timing` |
| 4. Latency depends on serving conditions | §§5.1–5.3, Tables 5–6, Figures 5–6 | [Repeated A100 vLLM service](a100/judges/README.md), [A100 LEVER and SQLite](a100/pointwise/README.md), [PostgreSQL and DuckDB](a100/engines/README.md) | `paper/table-05-latency.csv`, `paper/round-sensitivity.csv`, `paper/table-06-fetch.csv` |
| Exhaustive execution accuracy | §6.1, Table 7 | [Gold and coverage](a100/quality/README.md), [six judge references](a100/judges/README.md) | `paper/table-07-accuracy.csv`, `a100/quality.json` → `extended_gold_BIRD` |
| Remote reads under load | §5.4, Table 8 | [Remote SQLite and local M3 Pro MPS verifier](measurements/systems/README.md) | `paper/table-08-wan.csv`, `systems/wan/cluster/paired.csv` |
| Independent reference decisions | §6.2, Table 9 | [Rerun disagreements](a100/judges/README.md), [snapshot and engine audit](new/snapshot-audit/README.md) | `paper/table-09-drift.csv`, `snapshot-audit/summary.json` |
| Approximation and replication controls | §§6.3–7, Appendix A | [Calibration and gold flips](measurements/systems/README.md), [Spider 2.0-Lite](new/spider2-extension/README.md), [TableQA](new/tableqa-extension/README.md), [DuSQL](new/third-vote/README.md) | `systems/schedules/approx-summary.csv`, `systems/schedules/vote-summary.csv` |

## Reading the comparisons

* **Two denominators.** Table 2 reports both the extra work for text, (R − G)/G, and the saving for rows, (R − G)/R. Pruning a tournament to one representative per group changes the reference. Reordering the same matches preserves that frozen tournament.
* **Two bills.** Table 3 reports first-then-frequency minus frequency-first separately for G and R. In the six main panels R fell in all six and G rose in five. The two five-draw panels traded 67 and 72 more row executions for 15 and 18 fewer text executions. The wider 12-panel replay includes two interfaces on the same BIRD pools.
* **Two clocks.** The repeated A100 study covers 132 BIRD pools, three model sizes, two orientation protocols, eight paired rounds and five arms. All 240 blocks, 31,680 requests and 317,018 dispatched judgments remain in the analysis. Table 5 gives paired means and SDs. The separate sensitivity file retains the eight round differences and the shares contributed by the largest one and two. No slow rounds were dropped. Table 8 uses an M3 Pro client and MPS verifier with remote SQLite. Its clocks stay separate from A100 measurements.
* **Three different comparisons.** A stopping certificate uses only decisions observed during that run. Table 7 checks exhaustive outputs against gold. Table 9 compares deliveries to frozen and separately served references. A fresh judgment can differ even if the stopping certificate was valid.

## Rebuild the figures and archive

```sh
python3 -m pip install matplotlib
python3 figures/rebuild.py --data results/a100/plot-data.json --output plots
(cd plots && shasum -a 256 -c ../figures/expected-pdfs.sha256)
shasum -a 256 -c SHA256SUMS
python3 assemble.py ../reviewer-copy.zip
```

The six vector PDFs match the paper with Matplotlib 3.10.1 and the original rendering environment. Renderer versions can affect PDF bytes. The full replay checks the numerical inputs independently of fonts. The archive builder expects a new file path.

## Provenance and release boundary

This is an offline replay of measured operations and clocks. The [A100 guide](a100/README.md) separates the eight-round study, earlier controls and fresh scoring coverage. Archived collection records retain original hardware identifiers where required for provenance. They do not supply the paper's A100 latency estimates. The [source guide](SOURCE_GUIDE.md) identifies the upstream inputs and the additional steps required for fresh execution. The original generated SQL for 28 Luthor and 32 resampled TableQA pools is available here only through hashes and derived records. Private service logs, credentials, candidate text from restricted datasets and model weights are excluded.

Original software is under MIT. Original prose and independent measurements use CC BY 4.0. Upstream terms, including the LEVER noncommercial terms, remain applicable. See [LICENSE.md](LICENSE.md).
