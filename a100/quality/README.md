# Execution accuracy and verifier scores

Run from the artifact root with a fresh output path.

```sh
python3 a100/quality/replay.py --output results/a100/quality.json
```

The replay selects each winner before consulting execution accuracy (EX) labels. Compare selectors only on identical pools. The [Copeland replay](../judges/README.md) reports EX alongside the common 132-question BIRD baselines.

| Output field | Interpretation |
|---|---|
| `credit` | Extra R scores on questions where G stops at entry and total extra R scores |
| `GradeSQL.costs`, `LEVER.Spider.costs` | R and G scores for all questions, those settled by G at entry and the remaining questions |
| `vote`, `GradeSQL.EX`, `LEVER.*.EX` | Correct count, scorable denominator and EX percentage |
| `LEVER.BIRD132.counts` | First, first executable, vote, LEVER, any correct candidate and correctness strata on 132 common pools |
| `GradeSQL.BIRD_vs_vote` | Corrections and regressions against the eight-draw BIRD vote |
| `GradeSQL.guarded_order` | Score counts and question-level records on the 73 guarded triggers, plus the held-out comparison |
| `extended_gold_BIRD` | Sensitivity to extending the gold execution cutoff for BIRD Q701 |

## GradeSQL

The eight-draw BIRD execution records supply the tier, input identifiers, result labels and guard eligibility. The replay joins all 7,895 distinct top-tier verifier scores by question, key, input digest and SQL digest. This includes singletons. The FP16 native decoder uses a per-input seed from the first eight digest hex digits modulo 2,147,483,647. A decoded Yes takes its full-vocabulary probability, No scores zero and a missing decision scores 0.5. See [provenance.json](data/provenance.json) for the configuration. The two Spider panels use the [pointwise scores](../pointwise/README.md).

Nonempty success outranks empty success, followed by failure. Source order breaks ties. At each prefix, the replay tests each possible winner by assigning its unknown score one and the other unknown scores zero. Failures have SQL-specific labels. The guard also requires repeat-stable output of at most one row and no flagged instability.

All 1,534 BIRD questions contribute to the work counts. On 73 questions at least three eligible inputs include exactly one candidate outside the first candidate’s group under the substitution guard. Source order, moving that candidate first and moving the last candidate first cost 167, 110 and 187 verifier scores respectively. Excluding the prior 600 questions leaves 43 triggers among 934 arrivals. Moving the differing candidate first saves 36 scores, or 3.85 per 100 arrivals (95% database interval 0.94 to 7.83). The replay resamples the 11 databases in sorted name order with Python Random seed 61201 and 20,000 draws. Each draw retains all arrivals, including zero differences.

## Gold coverage

The vote uses the transported Spider interface on BIRD. EX compares SQLite row sets ignoring order and multiplicity, with the archived comparison retained for LEVER Spider. EX can be coarser than the result certificate. BIRD Q701 exceeded the 120-second gold execution cutoff. It contributes to costs and is excluded from primary EX. Its gold execution completed after about 161 seconds with an extended deadline.

[project.py](project.py) documents the conversion from the original EX audit and measurement return. The public replay reads numerical scores, question-local labels, hashes and per-slot EX bits.
