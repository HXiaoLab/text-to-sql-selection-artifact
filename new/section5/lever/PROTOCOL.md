# LEVER schedule replay protocol

Frozen before computing any new schedule costs. The published prior-order totals of 2,176 (G) and 2,786 (R) were known at design time. This historical Spider/LEVER tape has already been used for research and manuscript development. Leave-one-database-out selection hides the target database's costs when choosing a schedule from this fixed menu. It cannot turn the historical corpus into a fresh external validation set.

## Inputs and endpoint

Replay every arrival in the published projected tape, SHA-256 `4ccae1bfb7c9932879fd903fc2e8ea045a1cb685ed1577941ff36e2887e00dac`. Outcomes and source-order tie priority are fixed. A paid score reveals the first archived log-verifier value for that token key within this question and supplies every slot with that key. Add the shared value to each slot's float32 generator bound and round to float32. The exhaustive winner maximizes this sum, breaking ties by earliest source slot. Both contracts and all schedules have the same keys, priors, texts and already acquired guarded ordered-result groups. Unpurchased scores and the exhaustive winner are hidden. No inter-question memo or cold SQL acquisition is priced. G returns the winner's complete ordered result when certified, falling back to literal identity for ineligible executions. R returns the winner's literal SQL. Use the existing shared-input viable-slot certificate and select the earliest viable slot. Each schedule stops immediately when its requested certificate holds. Check against exhaustive on every row. The unit of work is a new within-question score key; do not translate calls to latency.

## Schedule menu

Each named rule defines a single continuation order given the information so far, independent of which contract stops it. Replay the same rule under both contracts. The order below also breaks ties when selecting between schedules on training or on the entire batch.

1. **prior**. The published decreasing float32 generator bound, then earliest source slot.
2. **source**. Original slot order.
3. **G-challenger**. Start at the best upper bound among viable slots. Once there is a purchased incumbent, target viable unpurchased slots outside its guarded result group, highest bound first. If no such contender remains, choose the best viable unseen slot.
4. **R-challenger**. Same rule using literal SQL classes.
5. **G-minority**. At every decision identify the viable group supported by the most distinct keys, counting a purchased incumbent as one. Break group ties by its best viable bound (use the actual score for the incumbent), then earliest source slot at that bound. Prefer the best viable unpurchased contender outside this group. This can resolve a sole dissenter before purchasing a supporting member of the largest group.
6. **R-minority**. Same rule using literal classes.

For rules 3–6 prefer the higher bound, then earliest source slot whenever choosing a contender. Fall back to the best viable unseen slot when the preferred set is empty. If the only viable candidate is the paid incumbent, both contracts have already stopped. Every purchase reveals an entire shared key. Fixed orders 1–2 visit their next unseen key even if already ruled out. Use the published two-ULP guard and tie-dominance rule among slots sharing a key.

## Comparisons and falsification

Report complete-batch totals and the minimizer set for each contract. A strict aggregate schedule reversal requires disjoint minimizing sets; report the excess calls for taking the other contract's first minimizer. Also report the per-question minimum within this six-rule menu. This hindsight choice is a lower bound on the work of any fixed member, not a global optimum over all legal controllers.

Hold each database out in turn, select the minimum total calls under each contract on all remaining questions, and apply each selection under both contracts on the omitted database. Report per-database choices and paired cost differences, totals and counts of increased/tied/reduced question costs. A deployment claim additionally requires different selected orders and positive aggregate excess for cross-contract transfer; describe variability by database. No performance search or policy tuning after opening this comparison. Provide reproducible per-question bills, prove the historic baseline by replay, and check returned row or literal identically for each schedule. Cite the tape's prior use separately from this newly frozen menu.

## Equal-mix workload

Added before calculation at coordinator request. For one G and one R arrival per question, compare the summed G+R calls of the best common order to the sum of the two contract-specific minima. For each held-out database also select one order by pooled training G+R cost and compare its held-out pooled cost to the two training-selected specialists. Compare both against prior to distinguish improving the common order from the marginal value of knowing the contract. Report total and per-arrival differences with denominator twice the question count.
