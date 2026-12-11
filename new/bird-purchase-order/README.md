# GradeSQL on BIRD · exception-first ordering

**Archived call counts, §4.1 and Appendix A.2.** Hold the result contract fixed and compare source order with scoring the single dissenting result first. On 73 guarded triggers this changes the bill from 167 to 110 calls. The rule saves 73 and adds 16 across all 1,534 questions. The two policies coincide outside the triggers.

The archived scoring ledger covers 977 inputs across the 180 questions triggered under either definition of result equality. It identifies the difference between orders, even where an absolute bill is unknown. The [full-panel replay](../../a100/quality/README.md) supplies the separate source-order G and R bills for all 1,534 BIRD pools in Table 2. The A100 measurements have their own inputs and clocks.

The rule was frozen on Spider. Earlier analyses had seen BIRD wording and five-draw fingerprints throughout, plus 600 complete eight-draw pools. The 934-pool check holds out only the other full eight-draw pools.

From this directory run the numerical replay with Python 3.11 or newer and assertions enabled.

```sh
python3 review.py --output replay
```

The command reconstructs the complete paired ledger in `replay/paired.json`, compares the bootstrap summaries byte for byte with the published `evidence/summary.json`, and writes `replay/independent.jsonl`. The independent routine compares the singleton's feasible score interval with that of the other group, using original-slot tie priority. It checks each measured arrival against the sealed bills. A request where both policies follow source order has a known zero difference. Absolute bills on unmeasured requests remain unknown.

The purchase rule was devised after examining Spider discovery arrivals 735 and 1590. The release retains its original implementation in `locks/group_order.py`, the preregistration in `locks/RULE.md` and the pre-score loss bound in `locks/COST.md`.

The policies see the same SQL executions and guard checks. The full-frame denominator is all 1,534 BIRD development arrivals across 11 database clusters. The conditional estimator divides by the endpoint's own number of triggered arrivals. For uncertainty the same 11 databases are resampled for both orders. The artifact records signed histograms, gross savings and losses, all-zero triggers, per-database contributions, deletion checks and prior-exposure sensitivities separately for each endpoint.

The acquisition code, source hashes, immutable enrollment and original scorer configuration are included. BIRD announced CC BY-SA 4.0 for its data on April 27, 2024. The enrollment audit established no common redistribution license for every underlying database and the separately released OmniSQL predictions. The archive contains question and candidate fingerprints, numerical observations and source-acquisition code. Reviewers obtain original questions, rows, candidate SQL and model weights from their publishers. For fresh acquisition, the source staging script packages both source JSON files alongside the SQLite images. The shared scoring and execution helpers are in the sibling `../gradesql-7b/` directory. Source revisions, accessions and the original instructions are in [the enrollment record](ROSTER.md) and [the reconstruction instructions](REPRODUCE.md). [BIRD](https://bird-bench.github.io/) · [OmniSQL candidates](https://github.com/RUCKBReasoning/OmniSQL/tree/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results)

## Frozen versions

| Item | Original research revision |
|---|---|
| Discovery implementation | `57fd906b77bb7d0cb649fe0d2ea381c52e599733` |
| Rule and decision criteria | `1e711e2c267a9f5e2a216f04796efbe56af6e921` |
| Pre-score order-cost derivation | `2d3adf9779dff2511cf20f1ca161abffe7a073f5` |
| Complete roster | `5da9b0a8aa775ea1dcc1f48e5b0fb0310e020e45` |
| Capture and eligible-purchase seal | `0d4e6dda3ee1919d05e5204c188764c9a144cff3` |
| Numerical results | `e4e15fc17b572ebf2e1a3d64237df8adebe86aa6` |
| Final experimental receipt | `ad9a5cc68798ee561da25a957380711586f0a2b9` |
| Independent judge implementation | `4a0fa4c999dcce7b7e22597fbc070a2e2a0e1312` |

The [experimental results](RESULTS.md) and [judge's paired reconstruction](JUDGE_RESULT.md) give the realized costs under both delivery rules. Every measured or structurally determined difference is represented in the sealed per-arrival ledger. Each endpoint has separate gross savings and costs; the 180-arrival trigger union supplies the denominator for scoring fidelity only.
