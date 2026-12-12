# Protocol for the December 11 workload and service analysis

This is a retrospective, descriptive extension of revision `2e212c11c4fd3abb3e23f975d32dda624d4c159d`. It uses the inputs pinned by that revision's SHA256SUMS. The overall work and latency means, the 14B anomaly, the 27 single-group and 105 other Copeland questions, and the aggregate directions of both evaluation orders on all eight Full rounds were already known. We commit these rules before computing the finer partitions, round directions, tails and sensitivity checks. There is no new held-out sample. Keep every question and round, including timeouts and extremes. Date and explain any changes.

## Candidate structure and work

The unit is a question with its original ordered list. Hold the database snapshot, selector, eligible inputs, reuse and tie priority fixed. Use the same recorded judgments or scores for both contracts and orders. For Copeland, use the same 132 BIRD lists after removing duplicate SQL, all three sizes, both prompt protocols, the original frozen vectors and the eight served Full vectors per configuration. For GradeSQL, use the 1,534 eight-draw BIRD lists in source order, including failures and question 701. Use the earliest eligible representative for each distinct verifier input, consistent with the original replay. Check for shared inputs with different SQL and disclose them if found. Use SQL-specific groups on failure.

For m eligible alternatives and g result groups partition before looking at scores or judgments.

1. One candidate (m = 1).
2. Several candidates, one group (m > 1 and g = 1).
3. All groups distinct (g = m > 1).
4. Mixed (1 < g < m).

Within each stratum report question counts and Full, R and G work, their differences and the number with a strict gap. For Copeland compare source order and cross-group first. Count lists whose schedules actually differ. Report paired changes in calls (cross-group first minus source order) by contract, including counts of increases, ties and decreases. Verify against the released totals. Distinct groups should force equal contract costs. Only mixed lists can change schedule. A violation requires investigation. Neither condition predicts the sign on an individual mixed list.

On each complete vector from each Full round, reveal just the judgments required by the schedule. Use the archived first-stop checks. Summarize the paired changes by size, protocol, round and stratum. For each configuration report how many of eight rounds have strictly positive R and strictly negative G changes in total calls. Keep zeros and exceptions visible. These are calls revealed in replay, without speculative dispatch. Within each frozen configuration also omit each database in turn and report the range of remaining paired differences and the number retaining both signs. A failed sign weakens the corresponding stability claim. Distinguish this from measuring another service run.

## Measured latency

Use all 240 blocks and 31,680 requests in `a100/judges/service.json.gz`. Validate question membership, arrival pairing, all eight rounds, the five arms and the total number of dispatched calls. Latency runs from scheduled arrival and equals arrival slip plus admission wait plus time after admission. Convert nanoseconds to milliseconds. Report each component mean, total mean and dispatched calls per block and across the eight blocks for each arm. Retain observed loads.

Report descriptive p50, p95 and p99 of request latency by block and for all 1,056 requests of each arm, size and protocol pooled across rounds. Use the empirical inverse CDF, rank ceil(p n) with one-based indexing. Quantiles of differences and differences of quantiles have different meanings. Only compare the latter within matched configurations. For each of the original 36 paired contrasts, report left minus right, positive/zero/negative round counts, mean component differences, and the range of mean paired differences after removing each entire round in turn. For both evaluation orders also report the number of rounds where the two contracts have opposite changes in the specified directions. A range including zero precludes a sign-stability claim. Verify the original means and calls. Retain the prior round and database intervals. Deletion ranges are sensitivity checks, not confidence intervals. Reused questions and few rounds preclude population claims about rare events. No load sweep or causal interpretation of queueing is attempted.

## Boundaries

Use only the public CPU records, no model inference, new service measurements, user study or new benchmark. Reuse the independent integral flow implementation for validation and describe its size and worst-case complexity. Do not claim a measured speedup or larger tested candidate lists. The client sets the contract. A structural test may avoid unneeded work under that contract but may never relax it. Do not infer semantic equivalence from an observed result group.

## Reporting note, December 11, 2026

After the planned partition, the GradeSQL CSV also cross-tabulates the previously audited SQL changes against the four strata. This additional diagnostic uses the same lists, groups and decisions. It does not change the classification or any primary work measure.
