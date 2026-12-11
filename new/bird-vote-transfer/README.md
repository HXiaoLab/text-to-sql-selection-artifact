# Execution voting on BIRD

**Frozen voting replay, Tables 2–3.** Add the prepaid executions to each additional bill to obtain the cold schedule totals. Running slot 1 first and then following frequency order therefore costs 4,463 executions for rows and 4,464 for text. The [gold audit](../../a100/quality/README.md) uses a separate comparator and denominator.

On 1,534 BIRD questions, cold frequency-first voting took 4,453 executions to certify a candidate with the exhaustive selector’s complete answer (G) and 4,538 to recover its exact SQL (R). The 85 additional executions affected 78 questions across all 11 databases. The paired difference was 5.54 executions per 100 questions, with a database-block 95% interval of [4.58, 6.36]. The earlier Spider experiment had also observed 85 additional executions, over 77 of 2,147 questions. Both use the same frequency schedule and stopping rule.

| Original Spider interface applied to the eight BIRD slots | Prepaid executions | Additional G | Additional R | R − G | Affected questions |
|---|---:|---:|---:|---:|---:|
| Cold, frequency first | 0 | 4,453 | 4,538 | 85 | 78 |
| Cold, source order | 0 | 4,696 | 4,696 | 0 | 0 |
| First candidate prepaid, frequency first | 1,534 | 2,929 | 2,930 | 1 | 1 |
| First candidate prepaid, source order | 1,534 | 3,162 | 3,162 | 0 | 0 |
| Full cache, either order | 7,722 | 0 | 0 | 0 | 0 |

Of the 78 affected questions, 71 cost one extra execution and seven cost two. Giving each database equal weight yielded 5.31 additional executions per 100 questions [4.37, 6.19]. Omitting one database at a time gave 5.29 to 5.81. All 85 additional executions came from successful-reference questions with no capped slot. Q531 in codebase_community accounted for the single extra execution after prepaying the first candidate. Counts measure calls on static public candidate pools. They give no wall-clock estimate.

## Why the gap occurs

BIRD Q394 asks for the number of powerful white-bordered cards, defining “powerful” through two nonmissing card identifiers. Eight draws gave three SQL texts. Five used the same COUNT expression without a column alias, two used a malformed hyphenated alias, and the earliest draw used a valid underscored alias. Frequency-first execution bought the five-vote form first. Its successful scalar already established the answer. Even if the earliest scalar joined that winning set, it would have exactly the same one-row, one-column result. Recovering the precise SQL took another two executions in this schedule. The two-vote text failed, then the earliest text returned the same count and became the native representative. In source order both contracts took two executions. The trace preserves all eight draws as [0,1,2,1,1,2,1,1], with frequency purchase order [1,2,0]. All references and traces are checked against the pinned publisher samples and the numerical tape.

## Agreement with the released selector

OmniSQL’s Spider path formats the winning text and returns a failure marker if all candidates fail. The BIRD path returns raw text and chooses among original slots on an all-error request. We ran both upstream selection functions in source order using the measured per-slot result-set equivalence classes. Each of the 3,068 exhaustive returns matched the corresponding contracted reference. The raw BIRD reference also agreed with the independently released raw author SQL on **1,528 of 1,528** requests with a valid candidate. Seed-42 all-error replay matched two of six released choices. The released array does not record the original random state. The four unmatched all-error draws carry zero observed contract gap.

The transported Spider reference matched the rendered publisher output on all 1,527 successful requests and returned its failure marker on the other seven. Its bounded execution hit a resource ceiling on 31 distinct raw texts across 19 questions. Rechecking those raw texts with the 10-second native timeout and without the additional VM/row caps retained 12 timeouts across seven questions. Native BIRD cold frequency still cost 4,453 versus 4,538. Native cold source order cost 4,694 for both contracts. The scored endpoint is agreement with a full selector. No gold SQL was used.

## Numerical replay

From this directory, using Python 3.11 or newer with assertions enabled, run the commands below. Choose a new or empty output directory. The replay checks every output against the full vote, rejects access to an unpaid result and regenerates 18,408 paired bills and the database-clustered intervals. The JSON provides database contributions, all affected primary IDs, fallback IDs, cache construction, and acquisition counts.

```sh
shasum -a 256 -c SHA256SUMS
python3 review.py --output /tmp/bird-vote-replay
```

The numerical package contains opaque within-question classes and hashes. The source procedures for a fresh acquisition use the original author archive and verified SQLite images. All 1,534 inputs have prior research exposure. This is a retrospective test of a rule frozen on Spider. [Acquisition](source/ACQUIRE.md) · [Frozen protocol](PROTOCOL.md) · [BIRD evaluator](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/train_and_evaluate/evaluate_bird.py) · [Spider evaluator](https://github.com/RUCKBReasoning/OmniSQL/blob/a66d732010c89fac4353488d1c59e0b06f92b742/train_and_evaluate/evaluate_spider.py)

## Independent verification

The independent checker imports no policy code. It enumerates which subsets of unpaid keys could join each hypothetical winning group and tests the first feasible stop along each schedule. Across 17,573 distinct masks, 832,676 assignments reproduced all 18,408 first-stop pairs. A second script checks the raw slot fingerprints against the earlier roster and independently reconstructs the native references, bills and clustered intervals. Both use Python’s standard library.

```sh
python3 independent/stops.py --addon . --output /tmp/bird-vote-judge
python3 independent/check.py --addon . --roster ../bird-purchase-order/roster.jsonl --output /tmp/bird-vote-judge
```

For the second command, supply the full roster path from the parent manuscript artifact if its bird-purchase-order directory resides elsewhere. A standalone copy can run the first command without the parent artifact.
