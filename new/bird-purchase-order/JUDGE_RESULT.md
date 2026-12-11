# Does scoring the lone differing result first pay for itself?

**Archived ordering control.** Across all 1,534 BIRD development questions, scoring the lone dissenting result first reduced the total verifier calls under both result-delivery rules. The data support changing the purchase order when this cache pattern occurs with these models. The comparison measures a change in verifier calls relative to source order on the same cached SQL executions. It preserves the exhaustive verifier's observed result. It does not measure SQL accuracy, identical selected SQL text, wall time, or optimality over other purchase orders.

## What the services knew

The rule was published at `1e711e2`, before the database roster at `5da9b0a`. The score-blind capture `0d4e6dd` then fixed both orders. In the highest execution tier, collapse repeated scoring inputs, retaining their earliest original position. With at least three such representatives, move the unique one whose result differs from the first to the front. Keep all others in their original relative order. Off-trigger, use source order. Both services use the same certificate and the same original tie priority. [Rule](locks/RULE.md) · [Loss bound](locks/COST.md) · [Database roster and exposure](ROSTER.md)

The complete natural frame contributed eight published OmniSQL-7B candidates per arrival. Its 11 databases are disjoint from the 40 Spider test databases used to develop the rule. BIRD has been used for other project analyses, including a previous eight-candidate study of 600 questions. All percentages below use actual arrivals, including timeouts and nontriggers. Across the two endpoints 180 requests triggered, with 61 in common. A single FP16 GradeSQL-Spider 7B generated all 977 eligible scalar scores on their union, with no repeated acquisition attempts. Cached executions determine the trigger before any score. Off-trigger, the two orders coincide and their paired cost difference is exactly zero.

## Paired measurements

A positive delta counts calls saved by purchasing the singleton first. Gross savings and extra calls sum different sets of questions. The cost totals in the fourth column apply to triggers. The final column includes all 1,534 arrivals.

| Result equality used before scoring | Triggers | Better / tied / worse among triggers | Source → singleton calls | Saved / extra | Net | Net per trigger, 95% CI | Net per 100 arrivals, 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|
| Complete ordered typed result | 168 (10.95%) | 62 / 71 / 35 | 353 → 246 | 142 / 35 | +107 | 0.637 [0.372, 0.966] | 6.98 [4.01, 11.19] |
| Guarded sharing of repeat-stable outputs of at most one row, with the frozen exclusions | 73 (4.76%) | 26 / 31 / 16 | 167 → 110 | 73 / 16 | +57 | 0.781 [0.380, 1.333] | 3.72 [1.67, 6.34] |

| Per-question saving in calls | −1 | 0 | +1 | +2 | +3 | +4 | +5 | +6 | +7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Complete result, triggered questions | 35 | 71 | 26 | 16 | 9 | 4 | 3 | 2 | 2 |
| Guarded result, triggered questions | 16 | 31 | 6 | 8 | 7 | 0 | 2 | 1 | 2 |

The intervals use 20,000 whole-database resamples of 11 clusters. The complete-result net was positive in all 11 databases. The guarded net was positive in 10, with two extra calls in student_club. Leaving out any single database kept savings positive, ranging from 5.48 to 7.63 per 100 complete-result arrivals and 2.84 to 4.29 under the guard. Removing one largest gain leaves +100 and +50 calls respectively. The prespecified remaining 934 questions also showed positive savings of 5.35 and 3.85 calls per 100. Omitting both databases with Spider training schema relationships gave 5.12 and 3.57 per 100.

## Why the change can pay

| Scores revealed afterwards | Complete-result triggers | Net calls saved | Guarded triggers | Net calls saved |
|---|---:|---:|---:|---:|
| All eligible inputs score zero | 37 | +96 | 14 | +44 |
| Singleton scores zero and another input scores above zero | 84 | +46 | 36 | +29 |
| Singleton scores above zero | 47 | −35 | 23 | −16 |

The all-zero case accounts for much of the savings. Removing it would still leave +11 and +13 calls respectively. When the singleton scores zero, an earlier majority member wins even in a tie at zero, and every possible winner returns the majority result. One score can therefore suffice regardless of how many other scores are positive. Moving one key to the front can cost at most one extra call. The cache pattern is visible before serving, whereas the score categories in this table are retrospective explanations.

* **Formula 1, arrival 880, both endpoints.** The first seven distinct eligible SQLs returned result A and the eighth returned B. The eighth scored zero. Two members of A scored about 0.618 and 0.461. The original order needed all eight scores to rule out B. Singleton-first needed one.
* **Toxicology, arrival 238, both endpoints.** The five results in original order were A, A, A, B, A. All five scores were one. Scoring the first member of A settles the exhaustive outcome via original tie priority. Scoring B first requires a second call to decide the tie. The cost rises from one to two.

## Independent checks and scope

The experimental owner compared certificates with exhaustive vertex enumeration and checked all 180 native winning slots. A separate judge compared the singleton's score interval with the majority's possible maximum after each purchase. It recovered every trigger, cost pair and signed difference and both endpoints' clustered intervals. Two additional full native decoding checks reproduced their recorded scalar values. Cold capture executed 8,458 distinct initial queries and 8,514 guard rechecks. The [archived scorer environment](evidence/environment.json) records native FP16 acquisition. The two orders reused this same evidence. No paired latency study was performed for these orders.

The current BIRD release is a census of these arrivals. Only 11 databases, one candidate generator and one frozen verifier contribute to the external comparison. A different score distribution or a cold database cache could change the economics. The [full-panel comparison](../../a100/quality/README.md) fixes the order and varies the delivery contract.

[Experimental results and source revisions](RESULTS.md) · [All 1,534 paired records, compressed JSON](evidence/paired.json.gz) · [Independent judge](judge.py)
