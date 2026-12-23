# BIRD candidate lists

[Printable guide](CANDIDATES.pdf) · [Python entry point](candidate_lists.py)

Run `python3.12 -B candidate_lists.py` from the package root. It reads the recorded outcomes on CPU, reproduces the comparison below and counts questions on which the changed databases distinguish two candidates. It uses only the Python standard library.

| Source | Lists | Eligible SQL statements | Judge settings | Copies per database |
| --- | ---: | ---: | ---: | ---: |
| OmniSQL on Dev | 1,528 | 8,154 | 8 | 30 |
| DPC on Mini-Dev | 343 | 1,232 | 4 | — |

The panels share questions. Use `(panel, qid, candidate ID)` as the key. Candidates are distinct statements within one question. Their IDs retain their positions before the execution filter, so there can be gaps.

## Try a comparison order

In Figure 3, source order skips the last pair. Reverse the order to ask for that pair first.

```python
from candidate_lists import lists

q = next(x for x in lists() if x.qid == 837)
print(q.counts, q.groups)
print(q.replay("original", "all"))
print(q.replay("original", "all", order=lambda remaining, seen: remaining[-1]))
```

The first replay takes four calls for either output. The second takes two for the rows and six for the SQL. An adaptive order can use `seen`, which maps each completed pair to wins for its first member. A pair costs two calls, one per prompt order. Only their combined score is available.

## Try a rule or a verifier

- To change the score, pass `weights={i: q.counts[i] for i in q.groups}` to `replay`. For the paper's weighted Split use `q.replay("lora", "split", "draws")`. The two weights count draws of a statement and of its whole group, respectively.
- For another rule, `q.play("lora", policy)` calls `policy(groups, counts, ask)`. Return a candidate ID. `ask(i, j)` returns wins for `i`. The replay charges two calls per distinct pair and returns the choice and cost. Compare it with your exhaustive choice by ID or by group.
- Load `lists(copies=True)` for OmniSQL. For a choice `i`, `q.ex[i]` gives the paper's original match and `q.matches(i)` gives the matches on changed copies. `q.contrasts()` yields pairs in which both statements match the original reference with identical rows and only one matches on every copy. The pair retains source order. Hide the labels when testing a verifier.

See the [field definitions and SQL lookup](data/README.md#complete-lists) and [judge names](data/README.md#models). The labels record agreement with the published reference, which can contain [annotation errors](https://vldb.org/cidrdb/papers/2026/p5-jin.pdf).

## Table 1 controls

OmniSQL, first 7B adapter (`lora`), source order. EX uses 1,527 scorable questions. Costs count judge calls across all 1,528 lists. Representative and Grouped average over their random choices.

| Rule | EX (%) | Full | SQL stop | Row stop |
| --- | ---: | ---: | ---: | ---: |
| Vote | 66.40 | 0 | 0 | 0 |
| Representative | 68.24 | 4,864 | 3,554 | 3,554 |
| Grouped | 67.65 | 15,564 | 11,204 | 11,204 |
| Omit | 65.29 | 15,564 | 11,546 | 10,938 |
| Split | 66.73 | 15,564 | 11,082 | 10,676 |
| Weighted Split | 68.11 | 15,564 | 11,368 | 5,736 |
| Copeland | 66.86 | 42,014 | 36,902 | 17,970 |
| Weighted Copeland | 68.11 | 42,014 | 38,288 | 8,500 |

## Selection on the 102 questions

On 163 OmniSQL questions, two candidates return the same rows and match the original reference, but only one of the pair matches it on all 30 copies. Section 6.3 uses the 102 questions where every eligible candidate returns the same rows. The selector can show those rows before calling a judge.

The full replay writes `results/baselines.txt`. To run just this comparison, install the [replay dependencies](README.md#reproduce-the-results) and run [the script](baselines.py) from the package root.

```sh
python -B baselines.py
```

The first block counts questions where the selected SQL matches the reference on all 30 copies. The first statement serves as the preview. It keeps matching on 60 questions. GradeSQL gains 14 matches and loses 14. Representative averages 61.5 matches over its random draws. Copeland ranges from 44 to 77 across the eight [judge settings](data/README.md#models).

The two intervals give the paired difference in percentage points, first resampling questions within databases and then resampling whole databases. The second block compares Copeland with Representative on all 163 questions, including 61 where the rule also has to choose the rows.
