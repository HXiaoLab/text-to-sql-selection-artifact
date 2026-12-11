# Execution accuracy and the cost of identifying SQL

Run from this directory with Python 3.11+ and NumPy. Keep the surrounding artifact tree intact.

```sh
python3 -B replay.py --output quality.json
```

The replay chooses each winner from the frozen selector evidence before consulting any gold label. It uses the same questions and selector as each reported row. Cross-method EX comparisons require identical pools. The separate [judge replay](../judges/README.md) covers the one- and two-direction Copeland references.

## Reading the output

| Evidence | JSON field | What is reconstructed |
|---|---|---|
| Figure 3, first five bars | `credit` | Extra calls on questions needing no score to establish the rows, divided by all extra calls for exact text |
| Fixed-order bills | `GradeSQL.costs`, `LEVER.Spider.costs` | All requests, row agreement at entry, and contested results. Each subgroup gives its own G, R and R−G counts |
| Exhaustive accuracy | `vote`, `Flash`, `GradeSQL.EX`, `LEVER.*.EX` | Correct count, scorable denominator and percentage |
| Same-pool controls | `LEVER.BIRD132.counts` | First, first executable, vote, LEVER, any correct candidate, and all-correct, all-wrong and mixed strata |
| Eight-draw BIRD | `GradeSQL.BIRD_vs_vote`, `GradeSQL.BIRD` | 53 corrections and 53 regressions versus voting, 211 text substitutions under G, and separate savings and extra purchases for both ordering rules |
| Scoring checks | `GradeSQL.tied_for_highest_among_distinct_keys`, `GradeSQL.overlap_audit` | Top-score ties in the leading tier, and the comparison against the earlier triggered subset |
| Supplemental gold coverage | `extended_gold_BIRD` | Reinstating Q701 only in the extended-cutoff sensitivity |

The BIRD GradeSQL source-order replay charges all 1,534 arrivals. On 864, G stops at entry. The corresponding R bill is 1,727 calls. On the other 670, G costs 2,018 and R costs 2,163. Both strata keep the same purchase order. The two Spider GradeSQL strata use separate balanced and competitive pools. A zero G denominator is recorded with a null percentage.

## Inputs and reconstruction

* [GradeSQL BIRD](../../new/bird-purchase-order/README.md) supplies eight-slot execution records, tier, input identifiers, row equality and guard eligibility. The full-panel A100 run supplied fresh FP16 scores for every distinct key in the highest available tier, including singletons. The acquisition check covered 8,458 token hashes. This numerical replay joins all 7,895 scored keys by question, key, input digest and SQL digest. It uses the [recorded model revisions](../models.json) and the native decoder. Each per-input seed is the integer from the first eight digest hex digits modulo 2,147,483,647. A decoded Yes takes its full-vocabulary probability, No scores zero, and a missing decision scores 0.5. The hardware and decoding configuration are in [provenance.json](data/provenance.json).
* Nonempty success outranks empty success, which outranks failure. Source order breaks score ties. At each prefix the replay tests each possible winner with that unobserved score at one and all other unknowns at zero. Failures have text-specific labels. The guarded variant also requires repeat-stable output of at most one row and no flagged instability. For the 180 previously scored BIRD pools, 31 of 977 numeric scores changed between runs. Winners, source-order bills and exception-first bills stayed unchanged. The full-panel estimates use only the new score vector.
* [GradeSQL Spider](../pointwise/README.md) uses A100 native scores and checks the winners against [archived Spider scores](../../new/gradesql-7b/README.md). Flash uses all archived group scores, with first-slot fallback when no group succeeds. The four fresh Flash checks are a separate comparison. LEVER and voting use the existing [schedule replay](../../measurements/systems/schedules) and original tapes.
* The offline labels in `data/slot-ex.jsonl.gz` and `data/vote-ex.jsonl.gz` record per-slot correctness. GradeSQL and Flash labels carry candidate hashes. Voting decisions are reconstructed from source positions and execution classes, with both BIRD interfaces checked. The reported vote uses the transported Spider interface. The two BIRD interfaces have identical question-level correctness. LEVER uses its own gold tapes. The BIRD 132 panel is a fixed subset of the 500 transfer pools.
* EX compares SQLite row sets, ignoring order and duplicate multiplicity, except for LEVER Spider's archived comparison and the [publisher CSV comparator](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/train_and_evaluate/evaluate_spider2.py) on the 32 Flash Spider 2.0-Lite questions. EX can be coarser than the result certificate. BIRD Q701 exceeded the 120-second gold cutoff. Its costs remain charged. The same gold SQL completed after about 161 seconds with an extended deadline and was independently checked. Its primary EX label remains missing.

The public package supports offline numerical reconstruction. It contains no model weights, prompts, candidate strings or raw database rows. For custodians of the audited inputs, `project.py AUDIT_DIRECTORY RETURN_DIRECTORY EMPTY_DIRECTORY` regenerates the numerical projections from the frozen EX audit and the verified measurement return. Source and return digests are recorded in the provenance file. The [source guide](../../SOURCE_GUIDE.md) describes access and restrictions on fresh execution.
