# GradeSQL work by candidate structure

The [protocol](../STRUCTURE_PROTOCOL.md) covers all 1,534 eight-draw BIRD lists in source order, including the six lists on which all executions failed and the gold timeout on question 701. This comparison uses the original same-rows contract without the additional substitution guard.

Run from the package root after the main replay and [paper table export](../paper_tables.py). For a separate check, choose an output directory in which the two filenames below are unused.

```sh
python3 -B workloads/grade.py --results results --output results/workloads
```

## Partition

[The script](grade.py) assigns all strata before reading the scores. It checks execution status and row counts, retaining positions from the highest available tier on each list. Tier 2 means nonempty success, 1 means empty success and 0 means failure. Of 12,272 positions, 11,632 qualify. Repeated positions for the same verifier input use the earliest eligible occurrence. No two different SQL candidates on a list share a verifier input. Across lists, 7,895 of 8,458 distinct inputs qualify, counting each input once per question.

For each list, `m` counts eligible representatives and `g` counts their result groups. Successful executions use complete result identities. Failures receive SQL-specific groups. The strata are `single` (m = 1), `unanimous` (1 = g < m), `distinct` (1 < g = m) and `mixed` (1 < g < m).

## Checks and outputs

The script compares each selected position and stopping count against the [original endpoint test](../a100/quality/replay.py). With earlier positions winning ties, the leader of a nonempty source-order prefix can win when all unseen scores are zero. Until the leader scores one, each unseen input can also win. G stops when every possible winner belongs to one group. R stops when one possible winner remains. Distinct groups force the same stopping count. Neither a shared group nor a strict work gap by itself implies a change in SQL.

- `grade-questions.csv` gives each zero-based question ID, database, stratum, tier, eligible positions before reuse, m, g, zero-based source positions delivered by Full and G, and work counts. R always delivers the Full position.
- `grade.csv` gives stratum totals and an `all` row. Work counts are verifier scores. `strict_gap` counts questions with R greater than G. `sql_changes` counts the subset on which G returns different SQL from Full.

The breakdown of SQL changes is an additional descriptive cross-check against the earlier audit. The totals are checked against Table 2, the entry and later counts in `a100/quality.json`, and the original [substitution audit](../changes/README.md). These are descriptive counts on the same lists.
