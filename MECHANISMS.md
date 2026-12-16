# Mechanism checks on the released observations

These are exploratory analyses added on 16 December 2026 after the aggregate contrasts were known. The [measurement protocol](acquisition/runner/PROTOCOL.md) covers collection. These checks reuse the same candidates, prompts, policies, answers, arrival schedules, scores and timing blocks. They do not supply a new test set. The comparisons under study are Source to Losses for exact SQL and Losses to Cross+Losses for the rows.

## Fixed judgments

For each recorded prefix, count calls involving the eventual winner and calls between its rivals. Identify the winner only after scheduling. This partitions the difference in calls without giving the order advance information.

For each mixed list, reveal the complete set of cross-group decisions and withhold every comparison within a group. Count how many groups still contain a possible winner. Check the resulting indicator against both recorded cross-first orders. This test never reads which order stopped sooner. With k calls per pair, let C be the number of cross-group calls. If two groups can still win, a cross-first order must use at least C + k calls. Compare that floor with the actual cost of Losses. Sum positive excesses separately from net changes.

Report both eight-draw size strata, split by the number of result groups. Repeat the calculation by excluding each database and by retaining only successful lists. To compare questions with themselves, retain eight distinct SQL statements and the same number of groups in the five-draw prefix and the full list. Pairs seen in both have identical judgments. This holds the question and group count fixed, while membership and group sizes may change. Check the two DPC cohorts and the OmniSQL prefix separately. Group count is available at entry. The test using all cross-group judgments is retrospective.

### Two changes from the same starting point

Figure 2 uses the mixed lists and Source under R as the common baseline. One change replaces Source with Losses while keeping R. The other retains Source and switches to G. Record the additional effect of switching to G after reordering separately. These totals use the original matrix outcomes.

In the second review on 16 December we also traced the comparison with the better fixed order for G. Restrict both OmniSQL lengths to the questions that were already mixed at five draws. Compare the call totals for Losses under R and Cross under G and report both costs relative to Losses under G. Check all eight judge settings, then omit each database in turn. A change in sign is a comparison between implementations. At any fixed order in frozen replay G can always stop by the R stop.

## How much work can an order avoid for exact SQL?

This 16 December addition follows inspection of the aggregate results and of individual losses. It revisits the original small-list minimum diagnostic because observing all winner pairs can entail unnecessary work. It extends only the arithmetic for a single prompt to larger lists. It does not change an order or its inputs.

- Sum the smallest number of calls that force Full's exact choice for each list using knowledge of all judgments. For at most five candidates, enumerate subsets of complete pairs for both prompt protocols, as in the acquisition protocol. Do not enumerate eight-candidate subsets. Keep the two calls for a pair together when k is two.
- For one prompt, let n be the number of rivals, d the winner's losses and a the number of earlier rivals. The minimum is n for an unbeaten winner and n d + a otherwise. This applies the [Copeland support count](https://arxiv.org/abs/2509.09312) with deterministic tie priority. Compare it to every available single-prompt enumeration. For two prompts with more than five candidates leave the minimum blank.
- Divide the reduction from Source to Losses by the gap between Source and this minimum, using totals within a cohort and judge. A nonpositive reduction refutes improvement. Report only complete cohorts for this fraction. The minimum is a retrospective comparison, unavailable as a policy.
- Split the single-prompt excess above the minimum into the winner's own observed losses and everything else. For an unbeaten winner, the latter consists of all comparisons between rivals. For other winners, it counts rival losses beyond the number required to exclude each rival. Separate lists where Losses costs more from those where it costs less. Inspect the position of the loss with eight candidates, the first candidate winning and only one loss. These selected cases describe the records and are not independent tests. There is no latency estimate for the hindsight minimum.

## Observable changes in selected SQL

This descriptive check was added on 16 December after the school example and substitution totals were known. It asks whether some of the changes in returned SQL involve a different number of joins, DISTINCT clauses or GROUP BY clauses. Use the existing SQLite inputs, without executing SQL. Compare Full to the selected candidate for Cross+Losses under G and, separately, for GradeSQL under G. Count each list once per setting, including a list with repeated verifier passes. Report substitutions, unparsed pairs and changes to any of the three counts. Zero changes would leave the example without broader support in that setting. Counts can miss changes to predicates, identifiers and expressions. They cannot establish semantic inequivalence, demand for exact SQL, or behavior on new data.

## Live service

Pair the two adaptive orders under G by question, scheduled arrival, round, model, prompt protocol and rate. Use the separate Full run in the same round to label requests before inspecting either adaptive latency. As a sensitivity check, repeat with frozen matrix labels. Reused questions and rounds do not constitute new independent samples.

Within each configuration fix the threshold at the pooled Losses p99. Count requests strictly above it under each order, including entries and exits. Vary the percentile, omit a round, a question or a database at a time, and restrict to completed first attempts in a shared process. Recompute thresholds within each subset. Pooled exceedance counts add across configurations. Percentiles and percentile differences do not.

Count every call sent, including calls pending at delivery. The two-prompt protocol completes one pair before starting the next. Partition each paired difference in time with calls outstanding into the change in pair count at the mean duration and the change in duration at the mean count. This symmetric identity handles variation in both factors. Report both all flagged requests and requests entering the tail. Only the latter condition on a high observed latency. The single-prompt protocol overlaps different pairs and has no corresponding per-pair attribution here.

Use only block deltas for server queue and prefill counters. Check their counts against all charged calls. Each block containing an entering request contributes once to a conservative bound on recorded queue time. The bound does not identify time waiting in other components, cache hits, or the effect of changing the schedule on other requests.

### Agreement across live blocks

As a second review check on 16 December, use the two-prompt requests to separate changes in the comparisons made from fresh judge decisions. In each matched triple, verify every observed adaptive response against Full for the same pair and prompt. Retain triples with no disagreement. Check the number of pairs sent by both orders, separately for all requests labeled by Full as needing a within-group comparison and for the requests entering the tail at the original threshold. With fixed outcomes the cross-group cost bound applies to these pair-at-a-time traces. A vanishing difference would weaken the proposed scheduling explanation. Agreement is a retrospective filter, and observed durations still reflect the surrounding traffic.

## Computation

The initial check covered the two adaptive G orders. To check coverage of R and the fixed baselines, we extended the same calculation on 16 December to all eight early-stopping policies under the two-prompt protocol. For each policy, measure the intervals between admission and first submission, between successive completed and submitted pairs, and before delivery. Each includes one decision plus any client scheduling and dispatch work. Check that their sum equals time after admission with no request to the judge outstanding. Report these as upper bounds on exposed checking time on the measured lists. Structural operation counts for larger lists come from the implementation. No additional timers, model calls or generated workloads are used.


## Additional checks after the first reading

These checks also use the existing records. They were chosen after reviewing the initial explanation.

- Repeat the masked possible-winner check with [maximum flow](engine/flow.py) for every frozen list, prompt protocol and judge and for every independent Full service request. The code compares candidate indices before grouping. The 38,048 records include repeated states. The original service used the subset checker.
- Mark calls only after scheduling. Within each mixed-list G prefix count cross-group and within-group pairs. Use one pair as the unit for comparing the effect across prompt protocols. The two last columns of `schedules.csv` use pairs, while `signed` uses calls. In every row, `signed = k * (across_pairs_added - within_pairs_saved)`.
- Examine entry-visible groups in each DPC cohort and OmniSQL length. In the service traces, form subsets of the same measured blocks. Requests shared capacity. No mixed routing policy is measured.
- Recompute the two p99 values within the subsets defined by the Full test. Separately, use each complete setting's Losses p99 as the common threshold for all subgroups in that setting.
- Join GradeSQL indices to the same Dev candidate labels as the pairwise study. Accuracy counts each scored question once. Time percentiles pool all four passes. The verifier uses the nearest rank and the pairwise service uses linear interpolation.

## Output guide

Run `python -B run.py --output results`. All paths below are relative to that directory. The small summary files in `diagnostics/` have copies in `expected/diagnostics/`. The large row files are reconstructed from observations. The primary tables and the added summaries use the same identifiers. In the matched traces, the order named `priority` is Cross+Losses under G. There `loss` means Losses under G. The timing bound file `windows.csv` uses the original arm names with an explicit contract suffix. Positive changes mean the former uses more work or time.

| File in `diagnostics/` | Unit and use |
|---|---|
| `schedules.csv` | Mixed lists by cohort, number of draws, model and prompt count. Positive winner extras and rival savings have opposite signs in the R balance. |
| `contracts.csv` | Call totals and one-factor changes on mixed lists. The `mixed_at_five` rows retain the same 598 questions at both lengths. See `diagnostic-rows/contract-omissions.csv` for database omissions. |
| `minimum.csv` | Total Source and Losses calls, coverage, exact-SQL minimum and the fraction of the gap closed. The two-prompt eight-draw rows with incomplete coverage have a blank minimum and a separate restricted row for at most five candidates. The subsets `first_loss_against_B` and `first_loss_against_C_to_H` have eight distinct candidates and the first candidate wins with one loss. |
| `substitutions.csv` | Full compared with the candidate returned under G. GradeSQL uses `k=0` to mark a pointwise verifier. Its entry and later rows distinguish substitutions already made by Entry from those that require another check. Join, DISTINCT and GROUP BY changes can overlap. |
| `groups.csv` | Eight-draw OmniSQL mixed lists by number of distinct candidates and groups. `added` and `saved` are gross counts. The lower bound on gross increases is `floor_excess`. |
| `prefixes.csv` | Five and eight distinct candidates for the same question, with a fixed group count. |
| `entry-replay.csv`, `entry-live.csv` | Measured policy contrasts by group count at entry for mixed lists. The live exceedance threshold is set on the whole configuration. |
| `split-credit.csv` | Changed groups under two-prompt forced splits, over the full set of lists and conditional on requiring a within-group pair. |
| `check-work.csv` | Checks along recorded Losses R prefixes with two prompts. The no-hit addition count covers the subset sum stage only. |
| `tails.csv`, `exceedances.csv` | Counts above a fixed threshold for the three mutually exclusive list classes. In `tails.csv` the p99 columns give the full configuration percentiles. |
| `within-p99.csv` | Quantiles recalculated within each Full-test stratum for each configuration. |
| `sensitivity.csv` | The column `higher` counts settings with a strictly higher percentile for Cross+Losses, with the cutoff recomputed after each omission. `clean` uses the same process and no previous failed attempt for both adaptive orders. `same_three` also requires this of Full. |
| `windows.csv` | Exposed decision intervals by setting and policy for the two-prompt protocol. |
| `durations.csv` | Time decomposition in milliseconds per setting, for all flagged or only entering two-prompt requests. A flagged request needs a within-group pair in the separate Full run. |
| `accounting.json` | Main numerical identities, aggregate bounds, question counts and verifier checks. |

In `diagnostic-rows/`, `minimum.csv` gives both the original small-list enumeration and the minimum used in the paper. Among first-candidate winners with one loss, `loss_position` is the opponent’s zero-based index. Position one is the opening pair. `question-1236.csv` traces both orders. Use `substitutions.csv` for the two selected indices and the three syntax indicators per list.

In `diagnostic-rows/`, use `offline.csv` and `group-omissions.csv` for individual lists and omission checks. Use `requests.csv` for the aligned service traces. The fields `loss_disagreements` and `priority_disagreements` compare the returned winner of each submitted call against Full for that exact pair and prompt. The flag `agree` requires both counts to be zero. For labeled, agreeing two-prompt requests, the minimum extra pairs due to priority are the positive part of `(full_across + 2 - loss_sent) / 2`. The `crossings.agreement` entries in `accounting.json` report that bound alongside the observed gross increases. It includes time with calls outstanding for both orders, Full and frozen classifications and the admission and client times. `blocks-with-entrants.csv` contains the distinct Cross+Losses blocks with at least one flagged request entering the tail. `question-219.csv` lists every prompt for the example in Figure 4, including the independent Full run.

## Later comparisons

The [CPU plan](COMPARISONS.md) separates changes of rule from changes of order. The [data dictionary](DATA.md) lists the additional diagnostics. All decision procedures can use source priority, group identifiers, draw counts and already observed comparisons. Reference labels enter accuracy summaries after selection.

For the large number of shuffled orders we use a second exact stopping implementation. Encode each candidate's rank by `m * wins - index` with zero-based source indices. At a prefix the candidate with the highest ceiling can attain it by taking all its remaining points. R can stop if its lower bound already beats every other ceiling. This comparison is also necessary. A rival can take every remaining incident win, and all other unobserved wins of the leader can be awarded away from it.

For G, take the group containing the candidate with the highest ceiling. That group has a feasible winner. Test whether an outsider can win by giving the strongest outside candidate its ceiling and awarding all remaining cross-group points away from the group. Only unobserved points inside the group are then forced. The subset capacity test on its members decides if they can all stay below that outside ceiling. The original implementation checks all candidate groups independently. The two tests agree at the first Source stop for both requirements on all 15,216 primary list, judge and prompt records.

For Omit and Split no unpaid points remain within any group. Consequently, a group is certain once the current leader outranks every outside ceiling. For representatives with positive weights, compute bounds on weighted points. Ties use the same priorities as the exhaustive rule. Representatives are fixed before checking each prefix. Exact averaging integrates over their draws only after the individual stops.
