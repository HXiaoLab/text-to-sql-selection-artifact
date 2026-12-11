# Does the SQL identity premium recur with a second generator?

**Frozen voting replay, Table 3.** Both five-draw pools use the same Spider questions. “Source-first” below means full source order. The separate [slot 1, then frequency replay](../../measurements/systems/vote-order.csv) moves just the first key before following frequency order. These are execution counts, independent of serving hardware.

On 2,147 matched Spider questions across 40 databases, retaining the native rendered SQL from an exhaustive five-slot vote cost 90 additional executions with Qwen2.5-Coder-7B-Instruct and 83 with OmniSQL-7B. This extends the frequency-first finding to a second released generator pipeline. The paired difference between pipelines was 0.33 queries per 100 arrivals (95% database-cluster interval −0.92 to 1.69). The experiment does not identify a difference in the magnitude of the premium.

| Generator and cache | Frequency-first G / R | Extra per 100 (95% interval) | Affected questions | Source-first G / R |
|---|---:|---:|---:|---:|
| Qwen2.5-Coder-7B-Instruct, cold | 4,542 / 4,632 | 4.19 (3.28, 5.20) | 90 | 4,727 / 4,727 |
| OmniSQL-7B first five, cold | 3,389 / 3,472 | 3.87 (2.98, 4.81) | 82 | 3,563 / 3,563 |
| Qwen, first key prepaid | 2,467 / 2,467 | 0.00 (0.00, 0.00) | 0 | 2,580 / 2,580 |
| OmniSQL, first key prepaid | 1,309 / 1,310 | 0.05 (0.00, 0.15) | 1 | 1,416 / 1,416 |

G returns an original candidate with the same complete rendered result as the exhaustive selector. R returns its rendered SQL text, including its failure fallback. Each query execution buys one token-key outcome. First-key caches cost another 2,147 executions per pipeline to build. Source-first had zero additional R costs on every arrival. The same 40 clusters were resampled for both pipelines. The five-slot panels share ten affected questions, with 80 affected only for Qwen and 72 only for OmniSQL. They use the same 2,147 questions and should not be pooled as independent studies.

## What changed the bill

| Opportunity or outcome (questions unless noted) | Qwen | OmniSQL first five |
|---|---:|---:|
| Repetition among five raw SQL texts | 1,463 | 1,772 |
| Repetition among five safe token keys | 1,552 | 1,926 |
| At least two successfully executed distinct raw SQL texts | 1,828 | 1,736 |
| At least two successfully executed distinct token keys | 1,795 | 1,445 |
| At least two competing successful native result classes | 612 | 372 |
| Frequency order buys a later key first, with an earlier distinct rendered SQL | 465 | 453 |
| That first purchase belongs to the exhaustive winning group | 449 | 446 |
| Affected questions with multiple successful native result classes | 13 | 8 |
| Affected questions where G actually returns different rendered SQL | 82 | 77 |

Every affected question had a previously unbought earlier text when G stopped. With Qwen all 90 cost one extra execution. With OmniSQL 81 cost one and one cost two. In eight Qwen and five OmniSQL affected cases, G happened to deliver the native text before R could guarantee that it would. The premium appeared in 33 databases per pipeline. The largest contribution was nine reads from customers_and_orders for Qwen and eight from pilot_1 for OmniSQL. Exact per-database counts and signed differences are in the replay summary.

Spider arrival 1 (zero-based) asks for a count of clubs. Qwen's first two slots count the club identifier and give the aggregate an alias. Its next three count rows with COUNT(*). Both expressions return one row containing 9. With one purchase of the three-vote expression, its full scalar result is guaranteed. An execution of the earlier expression settles whether the original selector returns that earlier SQL. Frequency order costs G one read and R two. Source order costs both two.

## How capable and diverse were the pools?

| Single-image agreement using the measured width-aware comparator | Qwen | OmniSQL first five |
|---|---:|---:|
| First slot | 1,540 / 2,147 (71.73%) | 1,757 / 2,147 (81.84%) |
| Exhaustive common selector | 1,601 / 2,147 (74.57%) | 1,774 / 2,147 (82.63%) |
| Any of five formatted candidates | 1,799 / 2,147 (83.79%) | 1,910 / 2,147 (88.96%) |

Gold is used only after the selection policy is fixed. All reference queries succeeded. The comparison preserves width, column positions and multiplicity. It preserves row sequence when the reference SQL contains an ORDER BY. It measures agreement with one frozen reference execution. The DPC authors' separate Spider evaluation reports 76.5% self-consistency and 84.8% pass@5 for the Qwen generator. Different scoring conventions and selectors can yield different figures. [DPC, Table 2](https://aclanthology.org/2026.acl-long.313.pdf#page=7)

## Inputs and interpretation

Qwen here is the released Qwen2.5-Coder-7B-Instruct candidate pool, upstream of the DPC reranker. Its generation program repeats the same schema-and-question prompt, collects concurrently completed requests in arrival order and extracts SQL. It appends successful responses without ranking by SQL execution or deduplicating strings. The default is five requests at temperature 0.7. The publication supplies five SQL entries per question. It omits the original chat responses, per-request seeds, timestamps and serving revision. OmniSQL-7B was specifically trained for text-to-SQL from Qwen2.5-Coder-7B-Instruct. Its first five released draws provide the matched comparison. Results generalize across these two prompting/checkpoint pipelines on the same images. Other model families, independent workloads and serving latency remain outside this test. [DPC generation source](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/baseline/run_sql_generation.py#L104-L145) · [DPC candidates](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json) · [OmniSQL training and base model](https://www.vldb.org/pvldb/vol18/p4695-li.pdf#page=10)

The common exhaustive selector gives one vote per original slot to its successful raw-result class (set of rows), breaks ties by first occurrence, chooses the earliest SQL in the winning class, then applies OmniSQL's renderer. DPC's final MDD/Pandas choice and OmniSQL's original eight-draw majority choice are different tasks. We rebuilt pool-level ordering, volatile-expression and unordered-limit guards from exactly five inputs in both arms. Width, duplicates and required order govern G, not the coarser vote group. There were 416 execution errors and two VM/deadline stops among 10,735 Qwen slots, versus 79 errors and no stops among 10,735 OmniSQL slots. Ten Qwen pools and zero OmniSQL pools returned the all-failure fallback. Qwen had 26 pools with at least one SQL whose formatting was not proved safe, one clock-flagged pool and eight unordered-limit pools; OmniSQL had zero, zero and five respectively. The policy keeps these arrivals with its original guards.

## Replay and raw-source reconstruction

From this add-on in the paper's full artifact tree, Python 3.11 or newer replays the published numerical observations. The parent directory structure supplies the existing voting and SQL-observation modules. SHA256SUMS covers the files in this add-on; parent source originated at 7532e9a3ea806d2b69fb5ab32c113fea6b8ad72b.

    python3 review.py --output replay

The run checks every stopping decision against its exhaustive output, writes a per-question ledger and summary, and runs the independent certificate checker. It verifies all three output SHA-256 values in expected.json. The independent implementation enumerates all feasible completions at each distinct payment mask, including failed queries, known and new result classes, empty results and first-position ties. Its 16,611 masks and 455,063 possible worlds confirm all 17,176 paired bills, 34,352 first stops, admissible delivered representatives, purchase traces and cluster intervals. Its fully prepaid check needs 7,046 Qwen or 5,234 OmniSQL cache-building executions and zero further reads. The observation tape holds anonymous raw and formatted SQL digests, token-key classes, shape declarations, statuses, row counts, native and richer output classes, reference comparisons and the separately reconstructed exhaustive winner. Integer classes are local to one pool and interface. Full formatted rows and SQL strings can be obtained from the source recipe. No candidate completions or underlying database rows are included here.

For new physical observations, use Python 3.11+ with sqlglot==30.31.0 and an empty scratch directory. Let ADDON denote this add-on's absolute path and run the following commands in the scratch directory. The acquisition verifies the Yale release, the DPC source file and the OmniSQL prediction member. A byte-identical local copy of the Yale ZIP may be supplied to acquire.py with --yale. An existing pinned output of the parent source/omni/prepare.py may be passed with --omni-projection. The original physical run used Python 3.11.9, SQLite 3.45.1 and an immutable read-only connection.

    python "$ADDON/acquire.py"
    python "$ADDON/capture.py" --workers 4

Capture writes observations.jsonl.gz, the numerical input to review.py. In a fresh artifact copy, substitute that new tape to check the release's expected ledger and summary. The original SQL budget was 20 million VM instructions or ten seconds and at most 100,000 output rows. Version, unordered row iteration or deadlines may affect a fresh SQL run. Each physical run also independently reopens raw and rendered statements, checks all raw/full partitions, and reconstructs the exhaustive tie and rendered SQL fingerprint independently. All 4,294 measured pool references matched, and every R replay delivered the expected rendered text and the canonical original slot.

The Yale archive carries CC BY-SA 4.0 and its underlying databases have separate origins. HKUST publishes the candidates alongside MIT-licensed code. OmniSQL supplies its prediction archive for research use with no separate archive-wide redistribution license in the pinned release. This add-on distributes numerical observations, verification code and acquisition fingerprints. [Yale Spider](https://yale-lily.github.io/spider) · [HKUST license](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/LICENSE) · [OmniSQL predictions](https://github.com/RUCKBReasoning/OmniSQL/tree/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results)

## Reproduction receipt

The protocol was frozen and published at 1bafe9a0a7f737081d8ae4f031a50abeef47fa1d before the comparison. A second empty worker namespace downloaded all three original releases, reconstructed both panels from the pinned bytes, and reproduced the entire compressed 4,294-row observation tape byte for byte. The two worker namespaces were removed after terminal checks and both reservations were released. The quantitative add-on uses CPU-only SQLite replay.
