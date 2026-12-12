# What changed in the selected SQL?

The [audit protocol](../AUDIT_PROTOCOL.md) fixes the categories and coverage. Each of the 1,534 eight-draw BIRD development questions contributes once, including question 701 whose gold execution timed out. With GradeSQL and source order fixed, unguarded G returned the SQL selected by Full on 1,323 questions and different SQL on 211. All 211 substitutions preserved the recorded rows.

| First matching test | Questions out of 211 |
|---|---:|
| Same raw tokens after whitespace and comment removal | 12 |
| Additionally ignore unquoted ASCII case | 0 |
| Other pairs with the same parsed tree | 1 |
| Same tree after alias treatment | 32 |
| Trees still differ | 166 |
| Unclassified | 0 |

For the 166 remaining pairs, the first differing field in the following order gives a primary class. The last column counts every applicable flag. Subtrees can overlap, for example an aggregate in a projection. A change inside a nested query can also change a containing clause.

| Field | Primary | All flags |
|---|---:|---:|
| WHERE or HAVING | 126 | 126 |
| FROM or JOIN, including ON | 7 | 92 |
| GROUP BY, aggregate or DISTINCT | 31 | 94 |
| Projection | 1 | 111 |
| ORDER BY, OFFSET or LIMIT | 1 | 24 |
| Other | 0 | 0 |

Question ID 9 is the first different-tree example. Full counts rows after one join. G counts distinct values after two joins. The audit describes syntax only. It cannot establish semantic inequivalence, harm on other database snapshots or demand for either contract.

## Reproduce the counts offline

From the artifact root, use Python with NumPy and assertions enabled. The main replay includes this command. For a separate run choose a fresh directory.

```sh
python3 changes/replay.py --output results/changes
```

The independent [decision check](replay.py) recomputes the earliest source-order stops. At every prefix, the current leader can win. Each unseen candidate can also win unless the leader already scores one and wins ties. At entry every eligible input is possible. For each question the checker verifies both stopping positions and counts against [the original implementation](../a100/quality/replay.py). It joins the resulting Full and G positions and SQL digests to [the recorded syntax labels](audit.json). It writes `summary.json` and `pairs.csv` with zero-based question IDs and source positions. The offline tally uses stored syntax labels. Regenerating those labels requires the original SQL.

## Rebuild the labels from the public predictions

Use the [OmniSQL prediction release](https://github.com/RUCKBReasoning/OmniSQL/tree/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results). Extract the original `OmniSQL_eval_results/OmniSQL-7B_dev_bird/sampling_.json` without reformatting. The [BIRD acquisition procedure](../source/bird/ACQUIRE.md) also produces this file as `preds.json`. No database or model weights are needed for the syntax check. The script checks the [file hash](../source/bird/inputs/sources.json) and all 12,272 ordered candidate hashes. In a Python environment with NumPy, run the following from the artifact root.

```sh
python3 -m pip install sqlglot==30.31.0
python3 changes/check_examples.py
python3 changes/classify.py --predictions /path/to/preds.json --output fresh.json
cmp fresh.json changes/audit.json
```

[The classifier](classify.py) parses one SELECT or compound query with SQLGlot's SQLite dialect and error level RAISE. Unsupported or multiple statements and parser failures remain unclassified. The lexical checks use original token spans to preserve quoting, escapes and literal contents. The tree comparison uses node types and their ordered arguments, excluding comments and source metadata. The alias check removes output alias declarations and normalizes unambiguous local table qualifiers by source position. It conservatively retains unresolved references, including correlated references to outer queries. It does not attempt schema-aware name binding. Clause checks compare the resulting subtrees in traversal order, so spelling and qualification differences can still count. The CSV and JSON release contains no candidate SQL.
