# When can moving cross-group pairs first change the order?

This [check](exposure.py) follows the [protocol](../EVIDENCE_PROTOCOL.md). It uses only archived candidate identities and execution results to determine the order of comparisons. Archived judgments, accuracy and verifier scores have no role in the ordering. From the artifact root, choose a directory that does not contain either CSV.

```sh
python3 -B workloads/exposure.py --output results/exposure
```

## Inputs and counting

- **DPC-132 and DPC-368.** The [Mini-Dev observations](../schedules/bird-transfer.jsonl.gz) cover five Qwen2.5-Coder-7B-Instruct draws on each of 500 questions from the [DPC release](../source/rebuild/sources.json). The [snapshot audit](../source/snapshots/README.md) identifies the 132 questions used for judging by taking twelve per database in hash order. The other 368 form the second panel. Both panels use Mini-Dev execution status and ordered fingerprints, including result width. The script checks question IDs, database, candidate order and partition on the 132 lists against the snapshot audit.
- **OmniSQL-5 and OmniSQL-8.** The [OmniSQL-7B inputs](../source/rebuild/README.md) cover all 1,534 BIRD development questions on Full Dev. We check the [eight original draw digests](../source/bird/inputs/roster.jsonl) against the [execution capture](../source/bird/inputs/evidence/capture.json.gz). We use the first five draws and all eight draws separately, taking each prefix before collapsing repeats. Successful candidates are grouped by the recorded complete result digest. We check the induced partition against the archived execution labels. All 8,458 distinct candidates counted within eight-draw lists participate, including those that the [GradeSQL eligibility rule](grade.md) would exclude. We use neither the cold vote's row sets nor its formatting step.

Each list retains distinct original SQL in first-occurrence order. An execution without a complete result, including an error or timeout, gives that SQL a group of its own. Successful empty results remain eligible. The comparison uses the observed sequence even if a fresh run might change it. Result digests are compared only within a list, never across sources or snapshots.

The source sequence lists unordered candidate pairs in lexicographic order. The stable partition moves pairs in different result groups before those in the same group. It changes the sequence exactly when some same-group pair precedes a cross-group pair. This requires a mixed list. Some mixed lists already have the cross-group pairs first.

## Results

| Panel | Lists | One candidate | One group, multiple candidates | All distinct, multiple candidates | Mixed | Order changes | Changes among all-success lists |
|---|---:|---:|---:|---:|---:|---:|---:|
| DPC-132 | 132 | 2 | 25 | 37 | 68 | 62 | 28/60 |
| DPC-368 | 368 | 4 | 73 | 92 | 199 | 181 | 108/203 |
| OmniSQL-5 | 1,534 | 88 | 752 | 96 | 598 | 502 | 415/1,399 |
| OmniSQL-8 | 1,534 | 55 | 686 | 42 | 751 | 699 | 547/1,358 |

The original [judge comparison](orders.md) used Full Dev groups and had 67 mixed lists with 61 changed orders. Switching the same candidates to Mini-Dev changes the partition on questions 37 and 937. Question 37 stays mixed with a changed order. Question 937 moves from distinct to mixed with a changed order, explaining the extra list here.

The panels overlap. In particular, the five-draw OmniSQL lists are prefixes of the eight-draw lists. A change of sequence leaves open whether stopping costs change, by how much and for which contract. These counts do not transfer the judged preferences to other lists.

## Output columns

- `exposure-lists.csv` gives the source panel, question, database and number of original draws. The fields `m`, `g` and `successful` count distinct candidates, result groups and successful distinct candidates. `all_success` indicates that all distinct candidates succeeded. `first_positions` gives zero-based first draw positions and `groups` gives the first distinct candidate index in each candidate's group. Both lists follow candidate order. `stratum` is `single` for one candidate, `unanimous` for one group with multiple candidates, `distinct` for multiple candidates in different groups, and `mixed` otherwise. `changed_schedule` denotes a changed sequence of pairs.
- `exposure.csv` reports the whole panel and its all-success subset separately. `candidates` sums the list sizes. `min_m`, `max_m` and `m_1` through `m_8` give the range and histogram of list sizes. The remaining columns count lists in each stratum and lists with a changed order.
