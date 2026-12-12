# Figures for Same Rows or Same SQL?

The seven linked PDFs are the reference figures. The numerical checks and rendering run offline. Use Python 3.11 or later. Rendering also requires NumPy and Matplotlib.

| Figure | What the figure shows |
|---|---|
| 1 · [Driver count](driver.pdf) | Eight Spider candidates produce two SQL predicates. A single update separates their counts. |
| 2 · [Copeland example](copeland.pdf) | Minimum certificates on BIRD 769 with the 7B judge and both prompt orders. |
| 3 · [Entry check](credit.pdf) | Of the additional verifier scores or judge calls required for exact SQL (R), how many occur when same rows (G) can stop at entry? |
| 4 · [Evaluation order](order.pdf) | Cross-group first minus source order for each contract with both prompt orders. Negative changes favor cross-group first. |
| 5 · [Latency](latency.pdf) | Left, the saving from R to G as a percentage of R latency in source order. Right, all eight paired rounds for the 14B judge with one prompt order, including the exhaustive selector (Full). |
| 6 · [Service sequence](chronology.pdf) | The final 20 recorded blocks at 14B, in execution order. Each marker is a block mean. |
| 7 · [Result retrieval](local.pdf) | Eager minus Capped mean latency at batch width one, in milliseconds per request. A filled point indicates that the database bootstrap interval excludes zero. |

## Rebuild and verify

Run these commands from the repository root. The numerical replay already calls the figure check. To repeat the check independently after the replay, use the second command. Choose an empty or new render directory.

```sh
python3 run.py --output results
python3 figures/check_data.py results/a100
python3 figures/rebuild.py --data results/a100/plot-data.json --output plots
```

To render directly from the included inputs, omit `--data`. The renderer checks both JSON files before drawing and compares each output to `expected-pdfs.sha256`. Add `--strict` to fail on any PDF byte difference. The reference build used Python 3.13, Matplotlib 3.10.1, NumPy 2.5.5 and DejaVu Sans. Font and renderer versions can affect the PDF bytes even when the numerical inputs agree.

## What the check covers

- Figure 1 uses zero-based Spider test index 1607, question 1608 in `tapes/vote.jsonl.gz`. The check verifies the two candidates, their counts, the original agreement and the winning position. The public tape stores result identities. The absolute driver counts and the edit are recorded examples in `examples.py`. Re-executing the original queries requires the upstream database and predictions.
- Figure 2 uses [BIRD 769](../workloads/evidence.md#reproduce-figure-2). The input check reads all four candidates and the six pairs of votes from the archived 7B judge. During rendering, `examples.py` enumerates the possible winners on all 64 subsets and checks all four minimum certificates.
- Figures 3–5 use `quality.json` and `judges.json`. The checker derives the shares and call differences from the frozen comparisons and the latency changes from paired round means in `live.blocks`. It writes the eight Full means for Figure 5 separately to `full-14b.json`. Each round covers 132 requests.
- Figure 6 uses the original block order in [the service record](../a100/judges/service.json.gz). The check reconstructs each mean from all 132 requests and matches the corresponding block in the judge replay. S denotes source order and X denotes cross-group first.
- Figure 7 and Table 12 use `pointwise.json` and `engines.json`. The three means in `policies_mean_ms` follow Preview only, Capped and Eager order. Each `U_minus_S_ms_95` array gives the Eager minus Capped estimate and its lower and upper 95% bounds. SQLite records the opposite difference, so the checker reverses the bounds after changing their signs.

The checker compares reconstructed values with `plot-data.json` and `full-14b.json` before writing both files beside the four replay reports. It uses the Python standard library. To check the distributed files themselves, run `(cd figures && shasum -a 256 -c SHA256SUMS)`.
