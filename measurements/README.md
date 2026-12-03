# Numerical supplement for the paired SQL delivery study

Both services deliver an existing candidate. **G** preserves the full selector's answer on the measured database image. **R** preserves its SQL text. Each paired record uses the same question, candidate pool, cache and schedule. **X** counts additional SQL executions and **V** counts additional verifier scores. A model's answer to the underlying natural-language question can be wrong under both contracts.

## Reproduce the tables

Download this directory into one folder, keeping the filenames. From that folder run the following command with Python 3.10 or later. It needs only the standard library and reads local data.

```sh
python3 reproduce.py > summary.json
```

The JSON contains paired counts, score and execution differences per 100 questions, timing contrasts, bootstrap intervals and the nine deployment comparisons. Each original database or table-content family is sampled as a unit. The script also enumerates the minimum number of verifier scores required on every Flash question with a complete result cache.

| Check in the JSON | Expected result |
|---|---|
| `omnisql_vote → 7/cold/freq` | G 3,698 and R 3,783 over 2,147 questions. The difference per 100 is 3.96 with database-clustered 95% interval [3.01, 5.01]. |
| `flash → enumeration` | The hot-cache minima for either goal total 239, 128 and 26 on Qwen/Spider, OmniSQL/Spider2 and strict Luthor. |
| `lever → stable_token/prior` | G 2,176 and R 2,786 over 1,032 questions, or 59.11 additional scores per 100 [35.93, 94.85]. |
| `verifier_clocks → LEVER` | 108 versus 122 singleton forwards in 40 timed services per goal. The paired difference averages 4.19 ms [−0.62, 10.15]. |
| `external_vote → TableQA-8/literal/strict_free_blanks/cold/freq` | G 45 and R 46. Changing the key to `lexical` gives 42 and 42. |
| `tableqa8_order_support` | The full schedules differed on 16/32 questions across 10/16 table clusters. Keeping only successful positive-width literals leaves a different relative order on 5 questions across 5 clusters. |
| `external_clocks → TableQA-8 → contrasts` | Cold frequency-first minus source-first is −0.0333 ms [−0.1056, 0.0088] for G and +0.0171 ms [−0.0098, 0.0601] for R. |

## Records and units

Question and cluster numbers are study-local labels. The three OmniSQL model sizes reuse question labels. The two TableQA panels share labels for repeated questions and identical table contents. Flash and LEVER label their separate collections independently. A cluster is usually a database. Spider2 groups two byte-identical databases into one family, and TableQA groups tables with identical content. Rows repeated across arms, caches or model sizes describe the same pool.

| File | Coverage and columns |
|---|---|
| `vote.csv.gz` | 38,646 rows. Each model size (7B, 14B, 32B) serves 2,147 questions under three caches and two schedules with lexical execution reuse. `first` in the *plan* column means source order. `first` in the *cache* column means its first execution is prepaid. `build_x` charges cache construction separately. `entry` records whether the most frequent key appears first. `earlier` counts unresolved earlier texts at the cold frequency-first G stop, capped at two. `g_lower`, `g_shortest` and `r_shortest` describe cold, hindsight certificate bounds and are repeated for the other rows. Output flags record comparisons to the full selector. |
| `flash.csv.gz` | 4,320 paired plan rows on 540 questions. Literal keys have cold, first and all-cache entries. Shared lexical keys have a cold control. `mass` means decreasing group mass. `same_path` compares the literal-key action sequences and is empty for the lexical control. |
| `flash_groups.csv.gz` | 824 rows covering all 540 questions. Each successful native group has its earliest slot, vote mass and archived yes probability when scoring applies. An empty group list is represented by zero mass and slot −1. For 0 or 1 groups the verdict needs zero scores. `frontier` records the outcome of the separate bounded cold-cache frontier search. |
| `lever.csv.gz` | 6,192 paired rows on 1,032 questions and 20 databases. Each question appears under two schedules (source and descending generator prior) and three score billing rules (candidate slot, same token sequence within physical batch, same token sequence within question). `slots` is the question's pool size. Complete execution results were prepaid for both goals. |
| `external.csv.gz` | 50,400 paired rows on 24 Spider2 requests, 4,080 public TableQA requests and 32 eight-sample TableQA requests. The 32 reuse questions from the larger TableQA panel. Counts cover literal and lexical keys and all three caches. The eight-sample panel adds the positive-width sensitivities with paid blank attempts and free rejection of visible blanks. `native_valid` and `strict_valid` record whether the winner has a positive-width result. Legal zero-row results with positive width remain valid. |
| `tableqa8_draws.csv.gz` | The 256 original TableQA-8 draw positions. `draw` is the zero-based source position, `literal` a question-local text identifier, `success` the recorded execution status (1 for success), and `width` the returned column count. These labels retain repeated samples and earliest-occurrence ties. |
| `flash_clock.csv.gz` | Four exhaustive warm references and 32 fresh timed complete services, with goal, SQL and score purchases, plan and wall time in milliseconds. |
| `lever_clock.csv.gz` | One exhaustive reference plus two timed services per goal on each of 20 databases. Each row gives billed forwards, milliseconds and identity checks. `same_as_first_path` refers to the first timed service on that question. |
| `external_clock.csv.gz` | 24,816 rows, each with ten service times in milliseconds. In `order`, f is frequency-first and s is source-first. The first eight entries are balanced crossover observations. The last two repeat the same plan to measure noise. All 248,160 observations come from the final corrected series. |
| `vote_bootstrap.bin.gz` | The vote study's 10,000 original multinomial replicates, one unsigned byte per cluster multiplicity, 40 columns in cluster-number order. Each row sums to 40. |

Vote and LEVER score intervals use the question-weighted ratio of paired charge differences to sampled question counts. External timing intervals first average the four repetitions for each plan on the same request, then give equal weight to each family. Flash and LEVER physical timing panels each have one request per selected database. The bootstrap uses 10,000 replicates, seed 20261201, with linearly interpolated 2.5th and 97.5th percentiles. The original external clock used NumPy PCG64. The standalone script implements its bounded integer draws directly. For a supported deployment reversal, the two goals must favor opposite schedules and both family intervals must exclude zero. Estimates for separate sources remain separate.

### Interpreting the TableQA-8 opportunity count

The schedules rank distinct literal texts by first appearance or by decreasing original eight-draw frequency, breaking ties by first appearance. A post-hoc check removes texts whose measured execution failed or had zero output columns from **both already ranked lists**. Of 32 questions on 16 table-content clusters, 24 had at least one successful positive-width literal and 23 had at least two (14 clusters for either count). Only five questions on five clusters retained a difference in relative ordering. Eligibility uses the complete observed pool, including executions the serving policy might never buy. This descriptive count preserves all 32 questions in the reported cost and timing comparisons.

## Source availability and provenance

The distributed files support reanalysis of the observed bills, the Flash full-cache minimum and the recorded service times. A cost row records the stopping decision under the specified policy. Re-executing SQL would also require the source programs, database images and original comparison rules. New model outputs or wall-clock measurements would constitute new observations.

- The OmniSQL releases contain the historical candidate and selected outputs. Yale distributes Spider under CC BY-SA 4.0. The collections include third-party images with their own provenance. This supplement contains numerical measurements derived from those inputs. [OmniSQL candidate archives](https://github.com/RUCKBReasoning/OmniSQL/tree/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results) · [Spider](https://yale-lily.github.io/spider)
- The public DPC candidate release and Flash-SQLite checkpoint identify the Qwen input and scoring model. The exact SQL used for the strict 28-question Luthor rebind is preserved locally. Full raw reconstruction of that arm depends on the sealed rebind. Its numerical costs and group observations appear in this supplement. [DPC candidates](https://github.com/HKUSTDial/DPC/blob/f75c759e58cc5b2b2a0d9b5227e38536e9a248ad/results/candidates/Qwen2.5-Coder-7B-Instruct_SPIDER_Test.json) · [Flash-SQLite model](https://huggingface.co/AlioLeuchtmann/flash-sqlite/tree/1d4e636366ad30d0fe5bc68027ccbf6e59b51aba)
- LEVER distributes the verification archive under CC BY-NC 4.0. Its source repository and Spider checkpoint provide the inputs for an independent model run. This supplement records costs computed from the historical scores and durations from a separate physical run. [LEVER verification data](https://github.com/niansong1996/lever#data) · [LEVER checkpoint](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d)
- The TableQA release's dataset terms specify academic use and prohibit commercial use and unauthorized redistribution. The two public competition submissions have separate source histories. The study's exact 256 newly generated completions are retained locally. Repeating their generation would require the original seeds, extraction contract, software and compatible numerical environment. [TableQA release and usage terms](https://github.com/ZhuiyiTechnology/TableQA/tree/46aff3e65ff5db1f90a4094a3c4c411f673b3a5c) · [First submission](https://github.com/Ted469/Games_NL2SQL/tree/5c5c26af995f1f09aa00bd8d339eb4031b91a0ea) · [Second submission](https://github.com/yangj96/nl2sql/tree/2cb0a38f56bee44d207072136a9f1c31419ece83)

The source record revisions are `04d314f76040af45c4668f8f0a668238c066e245` for voting, `7182aaed4f6b7ab0206fef7169b9941c61dc939b` for verification and `606920fb497013162939aef8051cc0d10855592a` for external measurements. The coordinating audit is `e4e9bb8faf5996e31e309eb8311a6ebf3eb890f4`. For readers who already hold these ledgers, the optional `project_records.py` reconstructs the nine CSV files from them. Its positional arguments are the vote directory, the verifier results directory, the external directory and a new output directory. The standalone analysis starts from the included CSVs and needs no repository access.
