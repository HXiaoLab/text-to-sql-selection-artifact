# What happened when the selected SQL ran again?

**Fidelity check, §6.2.** The 12 query pairs come from an earlier frozen LEVER run. This audit tests the portability of those selected texts using SQLite and DuckDB. It contributes no hardware timings and does not estimate the frequency of divergence in later A100 runs.

All 12 alternate SQL texts identified in the original prepaid LEVER service matched the exhaustive selector's SQL result on the original Spider database. Both service repetitions agree on each selected text. This check re-executes those programs, using their original strings. The roster is frozen in `manifest.json`. The mutation and portability tests use that roster independently of the timing device.

| Replay | Coverage | Observed outcome |
|---|---:|---|
| Original SQLite image | 12 pairs, 9 schemas | Both texts reproduced the recorded ordered output on all 12. |
| Test databases made for the same Spider reference query | 17 pair–image tests | All 17 returned the same ordered output for both texts. The output changed from the original on 14. |
| Five fixed test databases per schema | 60 pair–image tests | All 60 agreed. The output changed from the original on 45. |
| Union of those two panels | 76 pair–image tests, 61 distinct files | One test occurs in both panels. The two texts always agreed. On 59 tests the output row multiset changed from the original, and on 17 the ordered output stayed the same. All 61 files had changed table counts. |
| DuckDB 1.4.3, original data | 12 pairs | Ten pairs both ran and returned matching ordered rows. On one pair only G ran. On another pair neither program passed binding. |
| One deliberately inserted NULL, row 282 | 1 pair | The two anti-joins returned the same 5 rows before insertion and 5 versus 0 afterward. |

## Reading the evidence

The archived reference supplies a selected slot, program digest and ordered output digest. G and R refer to the strings actually delivered in the two stopping arms. R matches the exhaustive SQL text even when a duplicate occupies another slot. Each digest covers the number and positions of output columns and the complete ordered sequence of Python SQLite row representations. The bag digest retains duplicates. Column names are outside this comparison. The 12 pairs were chosen by the previous service's observed behavior. All counts here are finite counts, with dependence across questions, schemas and reused files.

Osokin, Saparina and Yarullin generated the external databases for query testing. All matched files were included; the five shared images per schema were fixed by their version and numeric query index. The generated files all passed SQLite quick_check. Seven car_1 files declared an uncheckable foreign key from car_names to model_list. The remaining 54 passed foreign_key_check and account for 64 paired tests on 10 requests, all in agreement. In the original nine databases, car_1, flight_2 and wta_1 already had 2, 2,400 and 1 foreign-key violations respectively. The manifest and records retain all of them. The generated instances describe a stress test of the observed choices. [Study](https://aclanthology.org/2023.findings-eacl.168/) · [Author release](https://github.com/ramild/TestSuite/tree/bbbbfb1beb6a57da199b662b5f82543d01b60321)

On row 282 the employee primary key is declared INTEGER and the evaluation's employee reference TEXT. The G delivery uses a correlated NOT EXISTS equality. On the original image DuckDB returns the same five rows as SQLite. The R delivery's NOT IN fails DuckDB binding for BIGINT versus VARCHAR. Both row 160 programs fail binding for DOUBLE versus VARCHAR. For the ten pairs with both programs runnable, eight also reproduce the SQLite ordered fingerprints for both arms. Row 475 has the same bag in a different cross-engine row order (no ORDER BY). Row 564 exposes a timestamp object in DuckDB and text in SQLite; its ISO representation agrees. One thread and the pinned SQLite scanner determine this replay. No timing claim accompanies it. [DuckDB SQLite extension](https://duckdb.org/docs/stable/core_extensions/sqlite/overview)

The row 282 existence test was specified after inspection of the suite and dialect results. SQLite permits a NULL employee ID in this ordinary table with its composite primary key. With foreign keys enabled, the insertion increases evaluations from six to seven and NULL employee references from zero to one. The ten employees and original evaluation rows stay present. Both images pass quick_check and foreign_key_check. The correlated anti-join continues to return the original five rows. The NOT IN delivery returns zero. This construction establishes one feasible separation for the measured pair. Its selection provides no estimate of how often evaluations acquire missing references. [Frozen intervention](WITNESS_PROTOCOL.md)

## Reproduction

Run the offline tally in this directory with Python 3.10+ and assertions enabled. It checks roster coverage and the result summaries from the 176 SQLite executions, 24 DuckDB executions and the targeted one-row intervention.

```sh
python3 check.py
```

To execute the SQL, obtain the original LEVER verification archive (CC BY-NC 4.0) and Spider databases (CC BY-SA 4.0). Extract the Spider database tree. The runner accepts the usual dbname/dbname.sqlite structure or a flat directory of dbname.sqlite files. It verifies the original LEVER ZIP, dev member, SQL texts, nine original images and every alternative image against manifest.json. The --fetch switch retrieves the 61 selected public suite images totaling 2,658,304 bytes from their authors. The suite code repository uses MIT. These external databases are retrieved from the publisher; this package contains derived counts and hashes. [LEVER data and terms](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) · [Spider data](https://yale-lily.github.io/spider) · [Suite download](https://github.com/ramild/TestSuite/tree/bbbbfb1beb6a57da199b662b5f82543d01b60321)

The following uses illustrative input locations. Use a fresh local directory for generated files. The measured SQLite version was 3.46.0. A separate stdlib implementation on 3.53.3 reproduced the ordered and duplicate-preserving fingerprints of all 176 original/alternative executions, and the targeted outputs matched byte for byte. Two complete runs on DuckDB 1.4.3 reproduced the recorded results. Unspecified output order can vary with the runtime. Check the per-request records when using other builds.

```sh
python3 -m venv replay-env
replay-env/bin/python -m pip install duckdb==1.4.3
replay-env/bin/python -c "import duckdb; duckdb.connect().execute('INSTALL sqlite')"
mkdir -p fresh
replay-env/bin/python replay.py --lever-zip /data/lever.zip --db-dir /data/spider_data/database --suite-cache fresh/suite --fetch --output fresh/records.json
replay-env/bin/python witness.py --lever-zip /data/lever.zip --db-dir /data/spider_data/database --output fresh/witness.json
cp manifest.json fresh/
python3 check.py --dir fresh --output fresh/summary.json
diff -u summary.json fresh/summary.json
```
