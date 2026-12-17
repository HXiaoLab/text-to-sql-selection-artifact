# Reading the measurements

All eight files in `data/` are gzip-compressed UTF-8 JSON Lines. Indices into a list start at zero. Database names and question identifiers are the public BIRD identifiers. There are no database rows, SQL statements, benchmark questions, reversible model inputs, credentials or absolute machine timestamps in these files.

## Counts from the candidate SQL

`operators.jsonl.gz` is keyed by `(panel, qid)`. Each candidate has three integer counts in the order `Join`, `Distinct`, `Group`. They count nodes in the whole SQLite syntax tree, including subqueries and DISTINCT inside aggregates. A null means the original execution was unsuccessful or a single query tree was unavailable. The `success` flag in `lists.jsonl.gz` distinguishes these cases. Among 9,804 successful candidates, 13 OmniSQL statements lack counts. A substitution with either tree unavailable contributes to the total number of substitutions and to `unparsed`, never to a confirmed difference.

See [the optional source check](acquisition/sql_counts.py) for the extraction. The counts enter only the description of selected SQL, after scheduling.

## Candidate lists and judgments

`lists.jsonl.gz` contains one object per candidate list. The key is `(panel, qid)`. `dpc` has 500 lists and `ops` denotes 1,534 OmniSQL lists. An array indexed by candidate refers to the first-occurrence order of distinct SQL in that list.

| Field | Interpretation |
|---|---|
| `db`, `old`, `original_index` | Database, membership in the 132-list DPC service sample, and position in that sample |
| `draws` | Candidate index at each original generator draw. The first five positions define the prefix. |
| `hashes` | SHA-256 of each distinct candidate's exact UTF-8 SQL |
| `success`, `groups` | Execution flag and earliest index in the group on BIRD Dev. Every unsuccessful candidate forms its own group. |
| `status`, `mini_status`, `mini_groups` | DPC execution status on Dev and auxiliary Mini-Dev information. Mini-Dev groups do not schedule comparisons. |
| `ex` | Candidate accuracy label, 1 for correct and 0 for incorrect. All entries are null on question 701. |
| `changed_question` | OmniSQL question wording differs from its DPC counterpart, if present. |
| `first_A` | Candidate shown as A under the hashed prompt order, by unordered pair |
| `judgments` | One A/B response sequence per judge. Each pair contributes two adjacent labels, hashed order and reversed order. |
| `grade` | For each OmniSQL draw, the candidate index, result category and result group used by GradeSQL. The categories are 2 for nonempty, 1 for empty, 0 for failure. |
| `grade_flags` | Recorded eligibility metadata for reconstructing the archived verifier input package. The measured policies use the category and group in `grade`. |

Pairs follow `combinations(range(m), 2)`. We recompute which candidate is A from the SHA-256 digest of a compact JSON array of the panel seed, database, question ID and two SQL digests. The low bit of the first byte selects the order. For the five-draw prefix, filter on both endpoints. Slicing the first few pairs of the eight-draw matrix would mix in later candidates.

## Live pairwise service

Each line of `live-q7.jsonl.gz`, `live-q14.jsonl.gz` or `live-q32.jsonl.gz` describes one successful block. `task` specifies model, prompt mode, offered load, requests per second, round, policy and schedule position. `session` is an anonymous process index local to that model. `failed` counts interrupted attempts for this block. All clocks are nanoseconds relative to block start. `drained_ns` is the end of all paid work.

Each element of `rows` is an array with the following order.

```text
[qid, planned_ns, arrival_ns, admitted_ns, delivery_ns, selected,
 possible_winners, observed_call_indices, outstanding_count, calls]
```

Calls are in dispatch order. One array represents one charged judge call.

```text
[pair_index, reverse, observations_at_dispatch, A_or_B, winning_candidate,
 submit_ns, received_ns]
```

The engine replays the returned indices in observation order and checks the next pair, prompt direction, winner, tie rule, call limit and earliest safe stop. It computes latency as delivery minus planned arrival. No unobserved label enters a stop decision.

### Block counters

`timers.jsonl.gz` contains one record for each completed service block. Join on numeric model size, prompt mode, offered load, round and arm. The six original files above and below keep their original formats. These four new fields are aggregate differences between the snapshots taken before issuing requests and after draining the block.

| Field | Meaning |
|---|---|
| `queue_count`, `queue_seconds` | Count and sum of the vLLM `request_queue_time_seconds` metric |
| `prefill_count`, `prefill_seconds` | Count and sum of `request_prefill_time_seconds` |

Both counts equal the number of submitted calls in every block. These are sums of per-call durations. Calls can overlap. Neither counter records which question waited, nor whether an individual call reused a cache entry. See the [measurement code](acquisition/runner/live_measure.py) and [vLLM 0.11.1 timing definitions](https://github.com/vllm-project/vllm/blob/v0.11.1/vllm/v1/metrics/stats.py#L275-L325).

## Fixed-order sessions

`fixed14.jsonl.gz` uses `session=0` for the earlier measurement and 1 and 2 for the two repeats. Each line contains session, prompt mode, policy, round, rate and a dictionary of requests. Each request has the following fields.

```text
[planned_offset_ns, dispatch_delay_ns, admission_wait_ns, after_admission_ns,
 submitted_count, selected_candidate, observed_pairs]
```

Each observed pair is `[directed_comparison_index, winning_candidate]`. Number the two directions of a pair consecutively in dual mode. The last three durations before the submitted count sum to latency. The separate historical file in the reconstructed ledgers never enters the repeat summaries.

## GradeSQL

`grade.jsonl.gz` has one block per pass and policy. Each request contains `[qid, elapsed_ns, selected_candidate, scores]`. Each score is `[candidate, value, duration_ns]`. The request timer includes the policy and verifier. The engine checks the highest available result category, source order, score bounds, repeated values, earliest stop and returned candidate against all remaining possible winners.

## Generated results

`ledgers/` holds per-list costs and choices, per-request latencies and call counts, rounds, interrupted-attempt counts and the historical control. `tables/` contains numeric summaries. `paper/` contains eight TeX fragments, five plot inputs and the checks behind numbers in the prose.

The files in `diagnostics/` and `diagnostic-rows/` cover the mechanism checks. The [analysis notes](MECHANISMS.md) list the diagnostic outputs.

The names `source`, `cross`, `loss` and `cross_loss` in code correspond to Source, Cross, Losses and Cross+Losses. For calls, deltas subtract the baseline from the alternative. In latency contrast files `A_minus_B` or `mean_diff_ms` is baseline A minus alternative B. In Figures 2, 3 and 5 a negative change indicates less work or lower latency. Figures 2 and 5 use percentages. Figure 3 uses milliseconds.

## Additional comparison files

The files below are in `diagnostics/`. The [comparison plan](COMPARISONS.md) gives sources, adaptations and what was known before the replay. `dpc` means the 368 remaining questions and `ops` means all 1,534 eight-draw lists unless a suite or cohort is named. `k` is the number of prompts per pair. Pair costs count each submitted prompt.

| File | Interpretation |
|---|---|
| `orders.csv` | Absolute calls by panel, model and prompt count. `beretta` and `swap` are native Algorithm 1 counts with stable and swap removal. Suffixes `_R` and `_G` apply the common test to the order in which distinct pairs were first requested. Random totals are means of 64 shuffles. The `loss_*_vs_*` columns use Losses minus its comparator. Omission columns give the extrema after dropping one database. |
| `phases.csv` | Totals by candidate count and final threshold. Elimination and verification count new calls across phases. `cached` counts repeated prompt equivalents avoided by memoization. `last_check` counts the last verification stage alone. `all_pairs` includes singleton lists with zero required calls. |
| `champions.csv`, `random.csv` | Same order accounting by whether the champion was unbeaten, and all 64 random totals. Trial numbers pair permutations across models and prompt protocols. |
| `batches.csv` | One prompt per pair. Digits denote maximum batch width. Unsuffixed Beretta fields give native work. Unsuffixed Losses fields give the full sequence without stopping. Append `_R` or `_G` to include stopping at a completed batch. Append `_batches` to count nonempty batches instead of calls. |
| `rules.csv` | `across` is Omit, `split` is Split and `full` is Copeland. `first_proxy`, `random_proxy` and `weighted` are tournaments with representatives. `paid` is each rule's exhaustive cost. `R` and `G` use its own first certified Source stop. Group and SQL changes compare exhaustive outputs with Copeland. `variable_group` counts lists where different representatives could change the winning group. Fixes and harms compare the row's rule with the named baseline. EX excludes question 701. Omission effects are in percentage points. |
| `orientation.csv` | `one_correct` restricts to pairs where exactly one candidate is correct. `both_A` and `both_B` count a repeated position after swapping the SQL. The denominator for `call_ex_pct` is twice the number of such pairs. |
| `exchanges.csv` | Two prompts for each pairwise rule. `a_to_b` counts changes from a to b. `bigger`, `same` and `smaller` use distinct SQL per group on lists where the winning group changed. Tied and unique strata compare original draw counts across at least two successful groups. They exclude unanimous and all-failed lists. |
| `switch.csv` | Switch selects Cross+Losses on exactly two groups and Losses elsewhere under G. `priority` denotes Cross+Losses. Differences use Switch minus the indicated baseline. |
| `p99-paired.csv` | Cross+Losses minus Losses in ms under G. Resample whole questions within databases with seed 161201 or paired rounds with seed 161202. Retain all occurrences of a sampled cluster, recompute both pooled percentiles, then subtract. |
| `processes.csv` | Within each process, pooled within processes, between processes and the two fixed R orders versus same-round Full. Numerators give changes of SQL and group separately. |

The detailed rows in `diagnostic-rows/orders.csv`, `diagnostic-rows/rules.csv` and `diagnostic-rows/exchanges.csv` use the same keys plus `qid`. Only the summaries ship as references. No service trace is mixed across policies to estimate the latency of Switch.

## Scoring and prefix checks

[Score analysis](SCORING.md) defines the five summaries produced by the score replay. The files use the question and candidate indices from the observation records above. In the per-question score file, alt_ex and alt_changed are exact fractions, with unscored questions contributing zero to EX totals. In the added-draws file, earlier and later are zero-based SQL indices. The group of an index is the first index with that result.
