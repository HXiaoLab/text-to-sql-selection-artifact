# Winning result shapes (Table 5)

From the root, use Python 3.11+ and a fresh output directory.

```sh
python3 measurements/appendices/review.py --output shape-results
```

`result-shape/table-5.csv` gives the positive-gap count and total question count for each exhaustive winning shape. The replay reconstructs the cold, frequency-first voting comparison for Spider and BIRD and the generator-bound, shared-key comparison for LEVER. It checks the archived purchases while rebuilding the shape categories. The exhaustive winner can be known only retrospectively. Zero delivered rows and all candidates failing have their own categories. A printed dash corresponds to an empty stratum with counts 0/0.

The last row is 77/2,147 for Spider vote, 78/1,534 for BIRD vote and 260/1,032 for LEVER. Question-level observations, shape counts, database summaries, independent voting checks and GradeSQL comparisons are under `result-shape/vote/` and `result-shape/scored/`. The code recomputes from the packaged observations, including recorded row counts, arities and equality-class IDs. It requires no database images or original SQL.

All 14 reconstructed files are checked against `shape/reference.json`. The LEVER shape inputs retain row counts and score-input identities for the historical pools. No service latency is inferred from these files.
