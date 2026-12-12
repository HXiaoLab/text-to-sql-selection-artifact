# Cold voting and row order

The list has one order flag. [The collector](observe.py) scans both the original candidates and the publisher's formatted versions. Adjacent unquoted `ORDER` and `BY` word tokens anywhere in a query require sequence equality for the entire list. SQLite whitespace and comments separate tokens. Quoted strings, quoted names and comment contents do not supply keywords. If the restricted lexer rejects an input, the collector still requires a sequence wherever a clause might start. It accepts even a substring `ORDER` followed after ordinary whitespace by `BY`, a comment opener or a non-ASCII separator, without relying on quotation or word boundaries. This can require a sequence unnecessarily. A malformed query with no possible clause prefix cannot supply a sorting clause.

The vote itself uses sets of raw rows. The flag controls comparison of the delivered rows. Both comparisons retain the original failure and tie rules.

## Offline regression

The default replay runs `python3 source/omni/check_order.py` with the two static shape hints supplied. Add `--parse-shapes` with SQLGlot 30.31.0 to recompute those hints. Both paths run SQLite in memory and exercise the collector, voting certificate and both schedules.

The synthetic list starts with a distinct two-row answer followed by seven copies of its descending variant. A block comment separates the two sorting keywords. Full takes the first answer. With the old bag flag forced as a negative control, frequency-first G takes the descending answer after one execution. Its sequence differs. With the corrected flag G and R both use two executions and return the first answer in either schedule. This witness checks the observed row order on the test engine. SQL does not guarantee the order of the first query.

## Recheck Table 4 against the original inputs

Use the [source guide](../../SOURCE_GUIDE.md#execution-voting-from-original-sql) for the OmniSQL Spider projections and DPC file and the [BIRD staging recipe](../bird/ACQUIRE.md) for its predictions. From the artifact root, set `OMNI` to the directory containing the three projected files, `DPC` to the five-draw JSON file and `BIRD` to the eight-draw `preds.json`. Python 3.11 or later with assertions enabled suffices.

```sh
python3 source/omni/audit_order.py "$OMNI" "$DPC" "$BIRD" > order-check.csv
diff -u source/omni/order-audit.csv order-check.csv
```

[The check](audit_order.py) verifies the five input SHA-256 digests and reconstructs each question's candidate positions, including repeats. It compares raw text digests with the five-draw Spider and eight-draw BIRD records. The eight-draw Spider tape stores local integer aliases. The check uses the pinned source projections, question and database alignment and local alias sequence there. To also check its pre-projection text digests, append `--observed "$OBSERVED"` before the redirection, pointing to the directory containing `observed{7,14,32}.jsonl.gz`. The recorded audit used those captures and gave the same counts both ways.

The [audit counts](order-audit.csv) cover 12,269 lists and 85,270 slots. The 47,923 distinct texts count each string once within each list. All 2,885 sequence flags and all 9,384 bag flags matched. No SQL from the benchmark is executed by this audit. It verifies order flags against the frozen observations and makes no claim about new database executions.
