# Recompute execution accuracy from the original SQLite files

The offline CPU replay uses the archived execution accuracy (EX) labels. This optional check runs the actual candidates and references again using Python 3.11+ and SQLite. It compares each fresh result with the archived vector after execution. It never publishes the SQL or returned rows. Use a private working directory outside the artifact, with `ART` set to its absolute root. Each command takes a new output file.

## BIRD development, eight draws

Start with the `source/` directory prepared by [the input builder](../rebuild/README.md) for GradeSQL, containing `dev.json`, `preds.json` and `db/*.sqlite`. The command checks the original file and database hashes, the 1,534 question IDs and the candidate hashes. It compares raw SQL for GradeSQL and the Spider formatting of each candidate for voting. Use `--ids 0 1 9` for a short check.

```sh
python3 "$ART/source/gold/collect.py" bird --source "$WORK/source" --output bird-ex.jsonl
python3 "$ART/source/gold/collect.py" extended --source "$WORK/source" --output extended-701.jsonl
```

The original primary limits were 120 seconds for a reference and 10 seconds for a candidate. The first pass caps results at 200,000 rows. The collector retries capped results in chunks, including the two large references at IDs 384 and 406. It compares sets of row tuples, ignoring order and duplicates. A failed candidate with an available reference scores zero. A failed reference leaves every candidate unscored. The frozen primary comparison retains all costs and excludes only question 701 from EX. The separate sensitivity command checks that reference with a 1,000-second limit and a larger page cache, also verifying its aggregate by an independent scan. Do not merge this run into the primary tally.

## Spider test, GradeSQL

Use the directory from [the OmniSQL Spider recipe](../../SOURCE_GUIDE.md#execution-voting-from-original-sql). The Yale archive provides the reference SQL. The 120 sampled questions use the same 30-second, 200,000-row SQLite materialization limits as the original pointwise check.

```sh
python3 "$ART/source/gold/collect.py" spider --source "$SPIDER" --yale "$WORK/source/spider_data.zip" --output spider-ex.jsonl
```

The output records each question, rendering, gold status, observed EX bits and archived EX bits. Differences cause a nonzero exit after the file is written. Query timeouts, database builds and clock-dependent SQL can affect the new results. The [five-draw BIRD and LEVER checks](../rebuild/README.md) have separate inputs and evaluation procedures.
