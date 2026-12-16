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

`ledgers/` holds per-list costs and choices, per-request latencies and call counts, rounds, interrupted-attempt counts and the historical control. `tables/` contains numeric summaries. `paper/` contains six TeX fragments, five plot inputs and the checks behind numbers in the prose.

The files in `diagnostics/` and `diagnostic-rows/` cover the mechanism checks. The [analysis notes](MECHANISMS.md) list the diagnostic outputs.

The names `source`, `cross`, `loss` and `cross_loss` in code correspond to Source, Cross, Losses and Cross+Losses. For calls, deltas subtract the baseline from the alternative. In latency contrast files `A_minus_B` or `mean_diff_ms` is baseline A minus alternative B. In all three charts showing percentage changes, a negative value indicates less work or lower latency.
