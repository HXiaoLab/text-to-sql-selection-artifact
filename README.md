# Same Rows, Different SQL: Execution Agreement in LLM-Based Text-to-SQL Selection

This repository contains the dataset, recorded runs and code for the paper.

A selector reaches the **row stop** when every SQL statement that can still win returns the same rows. It reaches the **SQL stop** when only one statement can win.

We measure the work between these two stops on BIRD and Spider. When the selector replaces an early SQL preview, we also check whether the two statements still agree on other instances of the database.

## Dataset

Section 2.5 of the paper describes this dataset. It holds 1,528 candidate lists from OmniSQL on BIRD Dev and 343 from DPC on Mini-Dev, with a judgment for every pair of eligible candidates. For OmniSQL it also records which candidates return the same rows and which match the reference on 30 changed copies of each database.

Run `python3.12 -B candidate_lists.py` to print the Table 1 baselines. The [guide](CANDIDATES.md) shows how to try a new selection rule or comparison order. The [one-page version](CANDIDATES.pdf) includes a worked example.

## Reproduce the results

Use Python 3.12 on Linux or macOS. Clone this repository or download [reviewer-artifact.zip](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip). Run the commands below in the repository root or in `package/` after unzipping the download.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B run.py
```

Once NumPy is installed, the replay runs offline on CPU and takes less than a minute on a recent laptop. It reads the recorded judgments, execution results and timings. You do not need model weights or benchmark databases.

The script checks the file hashes and SQLite copy routines, then verifies both stops by exhaustive enumeration on small lists. It writes the tables and figure data to `results/`. The last line confirms a successful run.

```text
PASS. Both tables and the reported figure data agree. Results in results.
```

Use `python -B run.py --check-only` to verify the files, or `python -B run.py --output results-2` to repeat the analysis in a new directory.

## Find a result

The paths below are relative to `results/`. The replay computes the estimates from the [data](data/README.md) and compares them with the values in [paper/](paper/).

| Paper | Main output | Supporting results |
| --- | --- | --- |
| §§1–2, Figures 1–3 | `paper/example.csv`, `paper/trace.csv` | `repeated.csv` compares repeated runs of the same selector. |
| §3, Table 1 | `paper/preserve.tex` | `orders.csv` and `accuracy.csv` cover the pairwise rules. `grade.csv` and `lever.csv` cover the two verifiers. |
| §3, Figures 4–5 | `paper/weights.csv` | Figure 4 compares four ways to weight a score. Figure 5 works through one list of five statements. |
| §4, Figure 6 | `paper/contrasts.csv` | `timing.csv`, `timing_by_class.csv` and `timed_accuracy.csv` compare the rules on the same requests. `dpc_folds.csv` records the comparison order chosen for each held-out database. |
| §5, Figure 7 | `paper/pipeline.csv` | `pipeline_a6000.csv` and `pipeline_rtx6000.csv` separate the two devices. `bird_controls.csv` covers voting, repeated draws of representatives and batch inference. |
| §6, Figure 8 and Table 2 | `paper/reuse.csv`, `paper/reuse.tex` | `previews.csv` and `replacements.csv` track changes to the preview. `equivalence.csv`, `references.csv`, `effects.csv` and `finishing.csv` compare the statements on other databases. |
| §6.3, the 102 questions with one result | `baselines.txt` | [Selection on the 102 questions](CANDIDATES.md#selection-on-the-102-questions) compares the preview, a random draw, GradeSQL and Copeland on all 30 database copies. |

For weighted Split in Table 1, the last three columns of `results/paper/preserve.tex` explain the gap between 11,368 calls to select the SQL and 5,736 to settle the rows. Unanimous lists need no calls. On mixed lists, the initial scores save 3,110 calls and later checks save 2,522.

## Redraw the figures

Use the same environment after running the replay.

```sh
python -m pip install -r figures/requirements.txt
python -B figures/plot.py results/paper --output plots
```

The script writes all eight figures to `plots/` in PDF, SVG and PNG formats. It draws the diagram in Figure 2 and the example in Figure 5 directly from the definitions. The other figures use the CSV files in `results/paper/`. Font availability can affect the layout.

## Repeat an experiment

The [experiment guide](acquisition/README.md) lists the datasets, models, hardware and commands we used to collect the measurements. It covers training, inference, timing and the tests on modified databases.

The [data guide](data/README.md) describes the records, the [candidate sets for Table 1](data/README.md#which-statements-can-win) and the confidence intervals. See [LICENSE.md](LICENSE.md) for licenses and attribution.
