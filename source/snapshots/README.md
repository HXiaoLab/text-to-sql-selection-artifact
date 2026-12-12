# The two SQLite snapshots in the judge study

Table 9 scores selections on Mini-Dev. The judge's delivery groups come from the full development release. The same question IDs and five DPC draws link the two measurements. Of the eleven database pairs, six match byte for byte. The file hashes differ for california_schools, european_football_2, formula_1, thrombosis_prediction and toxicology.

## Offline check

From the artifact root, run with Python 3.11 or newer and assertions enabled. Choose a destination without these two CSV names.

```sh
python3 -B source/snapshots/check.py --output "$OUT"
```

[check.py](check.py) starts from the 500 [Mini-Dev transfer records](../../schedules/bird-transfer.jsonl.gz). Within each database it ranks questions by ascending SHA-256 of the UTF-8 string `bird-native-v1|<database>|<decimal question ID>` and takes the first twelve. It collapses exact repeated SQL by SHA-256 in first occurrence order, keeping draw counts. The 660 positions yield 605 distinct candidates within the 132 lists.

- [full-dev.json.gz](full-dev.json.gz) contains the archived full development execution records projected to status and, when successful, column count, row count and a SHA-256 digest of the entire typed row sequence. Keys are question ID and SQL SHA-256. The file contains no group labels. The full development key for a successful query includes all three result fields. Each unsuccessful or skipped SQL has its own key.
- The Mini-Dev records supply status, ordered output fingerprint and EX. For the diagnostic Mini-Dev partition, group successful outputs by their ordered fingerprint and leave each failed SQL separate. Its fingerprint is SHA-256 of the UTF-8 Python representation of the pair of column count and list of row tuples. Compare the induced partitions on identical indices. The fingerprint encodings themselves differ between the two studies.
- The check compares reconstructed full development groups, multiplicities, Mini-Dev success and EX against [the published judge inputs](../../a100/judges/pools.json.gz). It also verifies EX agreement within each observed delivery group. This empirical agreement gives no guarantee on other databases.

The output `snapshot-candidates.csv` reports first-occurrence indices starting at zero, statuses, both groupings, frequencies, vote masses and selections. Each group ID is its first candidate index. The output `snapshot-lists.csv` reports differences, both all-success flags and the vote index and EX for each list.

## Delivery-group vote and EX

The [Table 9 vote](../../a100/judges/replay.py) sums original draw counts within each **full development delivery group**. It selects by Mini-Dev success first, then by largest group mass, then by earliest candidate index. This also defines the choice when every execution fails. Mini-Dev EX awards one for successful execution with the same set of row tuples as the Mini-Dev reference query, ignoring order and duplicates. The vote scores 53/132. The cold-cache voting experiment uses a different grouping based on sets of rows.

| Full development outcome | Mini-Dev outcome | Distinct candidates |
|---|---|---:|
| success | success | 433 |
| error | error | 161 |
| skipped by volatility filter | error | 10 |
| skipped by volatility filter | success | 1 |

The single success-bit change is question 1227, index 4. Both snapshots yield the same 60 lists with all candidates successful. Two lists change partition. On question 37, index 2 joins the group of 0 and 1 on Mini-Dev. On question 937, indices 2 and 4 merge on Mini-Dev. These differences concern the two recorded pipelines. Files, guards and encodings all enter the comparison.

## Optional CPU check from upstream files

Use a private `WORK` directory outside the artifact. Follow the [source guide](../../SOURCE_GUIDE.md) and [input layout](../rebuild/README.md). This check needs only the Python standard library and the following files under `$WORK/source/`.

- Use the `annotations` and `candidates` URLs in [sources.json](../rebuild/sources.json) for `annotations.json` and `candidates.json`.
- Extract the eleven `db/<name>.sqlite` files from the nested database ZIP in the pinned `full_dev` release. [The BIRD manifest](../bird/inputs/sources.json) gives each SHA-256.
- Extract the eleven `mini-db/<name>.sqlite` files from the `transfer` release in [sources.json](../rebuild/sources.json). The same entry lists their SHA-256 values.

```sh
python3 -B source/snapshots/check.py --work "$WORK" --output "$OUT_FRESH"
```

[rebuild.py](rebuild.py) verifies hashes and SQL order, opens immutable read-only connections, and checks each observed outcome against the archive before writing the same two CSV files. The full development pipeline skips lexical matches for volatile expressions or unordered limits. The historical filter flagged eleven candidates as volatile and zero for unordered limits. A match need not imply actual volatility. The full development hash starts with the column count and encodes each cell as a type byte, byte count and payload in row order. TEXT preserves raw bytes and differs from BLOB. Integer and floating values use big-endian signed 64-bit and binary64 encodings.

The check uses a two-second SQL budget on full development, 30 seconds on Mini-Dev and a 120-second retry for capped reference queries. Both use a 200,000-row cap. The full development check hashes after fetching the rows, whereas original acquisition hashed while scanning. No capped records occurred on this panel. Different SQLite versions, row enumeration or timeouts can cause a mismatch. Inspect the reported question and index before using a fresh run. The default check needs no upstream files or network.
