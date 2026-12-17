# Which comparisons change the answer?

The [score summaries](expected/diagnostics/scores.csv) use the same recorded judgments as Table 2. To reproduce them, run the [CPU replay](README.md). The five files below are generated under `results/diagnostics/` by [scoring.py](engine/scoring.py). Per-question records for the scores, pairs and added draws go to `results/diagnostic-rows/`.

## Scoring a skipped pair

Start with one question, one judge and both prompt orders. Hold all cross-group decisions fixed. Break ties by source order. For candidate i in a group of s distinct SQL statements, let c count its wins across groups and w its wins within the group.

| Rule | Score | Extra judgments within the group in Full |
|---|---|---|
| Omit | c | None |
| Split | c + s − 1 | None |
| Copeland | c + w | Two per pair |

In [scores.csv](expected/diagnostics/scores.csv), step1 measures the net change in correct answers from Omit to Split. Step2 measures the change from Split to Copeland. Each step counts errors fixed and correct answers lost. The difference is step1 minus step2. The order of these comparisons matters. Call counts in Full differ from those in an early stop.

For OmniSQL with the 14B judge there are 751 mixed lists. After all cross-group calls, 216 still admit winners in more than one group (need). On 62 of those lists, the measured winner belongs to a different group from the Split winner (changed). The other 154 require a within-group comparison even though the groups agree. The columns within_same and within_changed count calls made within groups by Cross+Losses under G on those two subsets. They include both prompt orders. A change in group need not be a change in correctness.

The columns new_group_max_rose and old_group_max_fell compare each group's highest score under Copeland with its own highest score under Split. Both can happen on the same list. The column winner_gained instead follows the winning SQL statement.

## Does the assignment of wins matter?

For each group, keep its observed vector of within-group wins and assign it to the members in every possible order. This corresponds to relabeling the candidates in the within-group tournament. A candidate keeps its original cross-group score and source position. Enumerate independently across groups and count each permutation, including those that give the same scores. The implementation combines assignments that have the same leading score and tie priority before combining groups. The expectations use exact rational arithmetic before export.

The relabeled_correct column sums the expected number correct. The relabeled_changes column compares the winning group with Split. The two gain columns subtract Split from that expectation and that expectation from Copeland. This is a conditional description of the observed scores. Computing it uses the within-group decisions, so it cannot save calls. A positive difference need not persist on another collection or under a database omission.

Which questions can change correctness? A question qualifies if its exact expected correctness is strictly between zero and one. Each possible assignment has positive weight, including the observed one. The four variable columns report the size of this subset and the numbers correct under Split, reassignment and Copeland. The subset can differ by judge. A question can change group without changing correctness.

For 14B on OmniSQL, 37 of the 1,533 scored questions qualify. On those 37, Split gets nine right, reassignment averages 17.964 and Copeland gets 21. Elsewhere every reassignment gets 921 right, six more than Split. Adding the subsets gives 924, 938.964 and 942. The 37 depend on the observed within-group win counts. The 216 in the guarantee check allow any possible outcomes before those counts are observed.

## What does a vote count?

- [ballots.csv](expected/diagnostics/ballots.csv) compares Valid vote with a vote that counts each distinct successful SQL statement once. A repeat can change the leading group. Both votes fall back to the first candidate when the Dev screen yields no usable result. The gap is Copeland minus Valid vote. The subsets none, one, tie and unique distinguish zero or one successful group from several groups with a tied or unique plurality. On DPC a candidate skipped by the Dev screen can have a positive Mini-Dev label.
- [executable-pairs.csv](expected/diagnostics/executable-pairs.csv) uses pairs with exactly one correct SQL statement. The successes column counts successful executions on Dev. Each pair contributes two calls. A flip means that swapping prompt order changes the winner. Accuracy weights calls equally, except in the paired_questions rows. Those rows weight each shared question equally and require unchanged wording and an eligible pair with two successful executions on each collection.
- [vote-length.csv](expected/diagnostics/vote-length.csv) counts fixes and harms from Valid vote to Copeland for each prompt protocol. Distinct_success requires all draws in the specified prefix to be different and successful. Matched_eight restricts the five-draw prefix to lists that meet this condition at eight draws.
- [added-draws.csv](expected/diagnostics/added-draws.csv) pairs the first five and all eight OmniSQL draws by question. Each prefix uses only its own candidates. Shared pair judgments agree by construction. The vote has k = 0. A newly available correct answer (new_opportunity) is a question with at least one correct SQL statement at eight draws and none at five. Converted counts these questions answered correctly. The columns no_good_vote, behind, tied and ahead classify the best correct group by its vote count among successful draws, relative to the best incorrect group. These four columns describe the same vote in every row of a given subset.

A new SQL statement can belong to an existing result group. In the last file, outside counts selected SQL statements absent at five draws and new_group_winner counts selected groups absent at five. Columns ending in old refer to the earlier SQL statements. Columns ending in old_group refer to the earlier groups. A singleton contains one distinct statement. Each unavailable execution is its own group. The same_groups subset requires at least one additional distinct statement and no additional group. The same_sql subset has no additional distinct statement.

## Scope

These are retrospective checks. The initial exchanges and the example with 216 and 62 lists were known before the breakdown by score maxima and paid calls. The length and vote diagnostics followed the initial breakdowns. All use existing records. No policy was fitted. Questions, judges and prefixes overlap. A comparison on successful executions or shared questions changes the sample.

The primary panels contain 368 DPC lists and 1,534 OmniSQL lists. Question 701 enters list, group and cost counts. It contributes neither a correct answer nor a fix or harm. The scored column gives the accuracy denominator. Omission ranges remove one represented database at a time and retain the units of the corresponding measure. A sensitivity to all-success lists and an omission from the full panel are separate checks.
