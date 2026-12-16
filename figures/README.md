# Drawing the three figures

The figures share a single script, marker vocabulary and column width. In the review package, generate the input CSVs by running `python run.py` from the root. Alternatively, use `expected/paper` for a quick redraw. The LaTeX and figure archives already contain the CSVs next to the script.

```sh
python -m pip install -r figures/requirements.txt
python figures/plot.py results/paper --output plots
```

From a directory containing `plot.py` and the three CSVs, use `python plot.py . --output redraw`. Keep assertions enabled. Each figure produces a vector PDF with embedded fonts and a 300 dpi PNG. The source canvas is 89 mm wide. The paper scales each PDF to one column. Regeneration uses Matplotlib 3.10.1, tested with Python 3.12. Arial, Helvetica, Liberation Sans and DejaVu Sans are tried in that order. The author renders with Arial and the Python wheels on macOS. Font substitution and the version of FreeType can change glyphs and file digests.

## Reading the figures

| Figure | Input | Meaning of a mark |
|---|---|---|
| 1 | `example.csv` | BIRD 837, the three distinct OmniSQL candidates, 14B, one prompt order. Each mark is the first safe stop along that row. Both marks at one call mean both contracts can stop there. |
| 2 | `mixed.csv` | Each row compares totals on the same 751 mixed OmniSQL lists. The circle changes Source to Losses under R. The diamond then changes R to G while keeping Losses. |
| 3 | `tail.csv` | Each row compares Losses to Cross+Losses for G. The circle is the change in the mean. The diamond is the change in the pooled 99th percentile. Each policy has 132 requests in each of nine paired rounds. |

The eight rows in Figures 2 and 3 are settings. Within each row, percentage change is 100 times (new minus previous) divided by previous. The two quantities in Figure 2 use different denominators. The 14B example discussed in each section carries direct numeric labels. The CSVs contain the other values. Segments connect the two marks for a setting and have no uncertainty interpretation. Table 3 reports intervals for its stated comparisons of means. There are no significance tests in these plots.

## Design and checks

The typography, palette and export baselines follow [Academic Figure Skill](https://github.com/TingxiYu/academic-figure-skill/tree/1df9940dd01ac939f072b12fe28d6353b79b90f9). The layouts adapt its annotation and group-spacing conventions to a call sequence and two paired comparisons. Each chart prints the units and directly identifies its series. Filled circles and hollow diamonds retain their distinction in monochrome. The zero line in each quantitative chart anchors the sign.

The release checks the plotting source against the skill's anti-pattern and code checks, AP-0 through AP-7 and CL-1 through CL-7. The drawing code checks input dimensions, values, percentages, safe stops, label bounds and pairwise text overlap. The example's unneeded call is explicitly marked. The quantitative panels preserve the full observed range.

Visual review covers VI-1 through VI-7 and VV-1 through VV-5. We reviewed the vector render at column size, the 300 dpi previews and grayscale copies. The checks cover the focal comparison, marker contrast, axes, margins, legibility, label occlusion, missing observations and consistency across figures. Cases 4, 6 and 10 of the skill's revision guide inform the common layout, contrast and schematic notation.

The baseline code is under the [Apache 2.0 license](LICENSE-Apache-2.0.txt). Original plotting logic and research measurements follow the [artifact terms](https://github.com/HXiaoLab/text-to-sql-selection-artifact/blob/main/LICENSE.md).
