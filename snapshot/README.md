# Do equal results survive a write?

The check in Section 7.1 follows 12 Spider questions on which G delivered different SQL from Full. Both repetitions selected the same substitution. The [roster](manifest.json) identifies the two candidates by digest on each question. The [SQLite protocol](PROTOCOL.md) fixes the alternative database images.

| SQLite comparison | Tests | Outcome |
|---|---:|---|
| Original snapshot | 12 pairs on 9 schemas | Both candidates reproduced the original ordered rows. |
| Images for the same Spider reference query | 17 | Both candidates agreed on all 17. |
| Five fixed images per schema | 60 | Both candidates agreed on all 60. |
| Union of the two alternative sets | 76 on 61 files | One test belongs to both sets. Both candidates agreed on all 76. The row multiset changed from the original in 59 tests. |
| [Targeted insertion](WITNESS_PROTOCOL.md) on question 282 | 1 | Before the insertion both candidates returned five rows. Afterward, NOT EXISTS returned five and NOT IN returned zero. |

The comparison preserves column positions, duplicates and row order. Column names are excluded. The [generated images](https://github.com/ramild/TestSuite/tree/bbbbfb1beb6a57da199b662b5f82543d01b60321) all passed SQLite quick_check. Seven files for car_1 had a foreign key that SQLite could not check. The remaining 54 passed foreign_key_check and account for 64 tests. The [records](records.json) retain integrity outcomes on all original and generated images.

The insertion was chosen after inspection. On the employee database, SQLite allows a NULL employee ID in the evaluation table's composite primary key. The insertion adds one evaluation with foreign keys enabled. Both snapshots pass the integrity checks. This example establishes that the candidates can disagree after a write. It gives no frequency estimate.

## Offline verification

Run `python3 check.py` in this directory. It checks 176 SQLite executions across original and alternative images and the separate [insertion results](witness.json). The top-level replay also verifies these counts.

## Optional execution on the source databases

Acquire the [LEVER archive](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) and [Spider databases](https://yale-lily.github.io/spider). Use the extracted development databases and set the two input paths below. The runner verifies archive, SQL and database hashes. The `--fetch` option retrieves the 61 pinned files from the suite authors. The original run used SQLite 3.46.0. Unspecified SQL order can vary across builds.

```sh
mkdir fresh
python3 replay.py --lever-zip /data/lever.zip --db-dir /data/spider_data/database --suite-cache fresh/suite --fetch --output fresh/records.json
python3 witness.py --lever-zip /data/lever.zip --db-dir /data/spider_data/database --output fresh/witness.json
cp manifest.json fresh/
python3 check.py --dir fresh --output fresh/summary.json
diff -u summary.json fresh/summary.json
```
