# Drawing the five figures

The figures share a single script, marker vocabulary and column width. In the review package, generate the input CSVs by running `python run.py` from the root. Alternatively, use `expected/paper` for a quick redraw. The LaTeX and figure archives already contain the CSVs next to the script.

```sh
python -m pip install -r figures/requirements.txt
python figures/plot.py results/paper --output plots
```

From a directory containing `plot.py` and the five CSVs, use `python plot.py . --output redraw`. Keep assertions enabled. Each figure produces a vector PDF with embedded fonts and a 300 dpi PNG. The source canvas is 89 mm wide. The paper scales each PDF to one column. Regeneration uses Matplotlib 3.10.1, tested with Python 3.12. Arial, Helvetica, Liberation Sans and DejaVu Sans are tried in that order. The author renders with Arial and the Python wheels on macOS. Font substitution and the version of FreeType can change glyphs and file digests.

## Reading the figures

| Figure | Input | Meaning of a mark |
|---|---|---|
| 1 | `example.csv` | BIRD 837, the three distinct OmniSQL candidates, 14B, one prompt order. Each mark is the first safe stop along that row. Both marks at one call mean both contracts can stop there. |
| 2 | `mixed.csv` | Each row compares totals on the same 751 mixed OmniSQL lists. The circle changes Source to Losses under R. The diamond changes R to G while keeping Source. The CSV also contains the change to G after switching to Losses. |
| 3 | `tail.csv` | Each row compares Losses to Cross+Losses for G. The columns give changes in mean and p99 latency in milliseconds. The diamond marks the p99 difference. The line spans its paired question bootstrap interval. Each policy has 132 requests in each of nine paired rounds. |
| 4 | `delayed.csv` | Recorded intervals for two prompts per pair on DPC 219 in round nine of the highest-rate 14B two-prompt setting. The dark BC segment spans the only within-group pair. The numbers above the bars are delivery times. |
| 5 | `bygroups.csv` | Change in mean latency from Losses to Cross+Losses under G on the 22 two-group and 45 other mixed lists. Each list occurs in all nine rounds. |

The eight rows in Figures 2, 3 and 5 are settings. Figures 2 and 5 show percentage changes relative to the original order. Each gray segment joins two different quantities. In Figure 2 both use Source R as their denominator. Figure 3 gives differences in ms. Resampling questions within databases retains all nine occurrences of each question and both policies. The 95% interval is the middle 95% of 10,000 paired differences in pooled p99. The CSV also gives intervals from resampling rounds. Table 6 reports separate intervals for the two stated comparisons of means.

## Design and checks

The typography, palette and export baselines follow [Academic Figure Skill](https://github.com/TingxiYu/academic-figure-skill/tree/1df9940dd01ac939f072b12fe28d6353b79b90f9). The layouts adapt its annotation and group-spacing conventions to two observed sequences and three paired comparisons. Each chart prints the units and directly identifies its series. Filled circles and hollow diamonds retain their distinction in monochrome. The zero line in each quantitative chart anchors the sign.

The release checks the plotting source against the skill's anti-pattern and code checks, AP-0 through AP-7 and CL-1 through CL-7. The drawing code checks input dimensions, values, percentages, safe stops, label bounds and pairwise text overlap. The first example marks the unneeded call. The time line checks both chronological order and placement of BC. The quantitative panels preserve the full observed range.

Visual review covers VI-1 through VI-7 and VV-1 through VV-5. We reviewed the vector render at column size, the 300 dpi previews and grayscale copies. The checks cover the focal comparison, marker contrast, axes, margins, legibility, label occlusion, missing observations and consistency across figures. Cases 4, 6 and 10 of the skill's revision guide inform the common layout, contrast and schematic notation.

The baseline code is under the [Apache 2.0 license](LICENSE-Apache-2.0.txt). Original plotting logic and research measurements follow the [artifact terms](https://github.com/HXiaoLab/text-to-sql-selection-artifact/blob/main/LICENSE.md).
