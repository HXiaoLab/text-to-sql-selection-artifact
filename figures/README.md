# Rebuild the six manuscript figures

Run from the release root. The first command reconstructs all measured data and checks the numerical values. The second renders vector PDFs. Omitting `--data` uses the supplied aggregate file.

```sh
python3 run.py --a100-only --output server-results
python3 figures/rebuild.py --data server-results/a100/plot-data.json --output plots
```

| Figure | PDF | Input and reading |
|---|---|---|
| 1 | `driver.pdf` | Spider driver example from `examples.py` |
| 2 | `copeland.pdf` | Constructed three-text certificate in `examples.py` |
| 3 | `credit.pdf` | Per-selector extra calls on pools resolved for rows at entry divided by all extra calls |
| 4 | `order.pdf` | Change from source order to cross-group first at a fixed contract. Negative values favor cross-group first. |
| 5 | `latency.pdf` | Savings from accepting rows at a fixed order, with exact-text latency as denominator. All eight rounds remain visible. |
| 6 | `local.pdf` | Prepaid batch widths and full minus capped fetch latency, with database-cluster intervals |

`check_data.py` joins the accuracy, judge, pointwise and engine reports, checks shared controls and validates every measured value against `plot-data.json`. `plots.py` draws Figures 3–6. The supplied reference hashes use Matplotlib 3.10.1 and DejaVu Sans. They validate rendering in a matching environment. A numerical check is independent of the PDF rendering check.
