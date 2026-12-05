# Cost-Aware Certification of Query Results and Exact SQL in LLM-Based Text-to-SQL

The two services return an existing SQL candidate from the same ordered pool. G must reproduce the exhaustive selector's rows on the same database snapshot and execution context, under the study's rules for width, column position, values, multiplicity and row order. Column labels can change. R must return the selector's exact SQL under its delivery interface. The archive contains the decisions, operation bills, service clocks and source reconstruction recipes.

The author's software uses the MIT License. Original documentation and independent measurements use CC BY 4.0. The license notice identifies the separate terms for upstream material, including LEVER verification data. [License and scope](LICENSE.md)

## Start here

Download the [reviewer ZIP](https://github.com/HXiaoLab/text-to-sql-selection-artifact/raw/refs/heads/main/reviewer-artifact.zip) and extract it, or clone this repository. From the directory containing `run.py`, use Python 3.11+ with NumPy. Each command takes a new or empty output directory.

```sh
python3 run.py --output results
```

To review the current measurement panels separately, run:

```sh
python3 run.py --measurement-panels-only --output panel-results
```

Both commands run offline once Python and NumPy are available. They replay the recorded evidence. Timing analyses reconstruct the published measurements, including their denominators and uncertainty. New database executions, model judgments and WAN measurements require their original inputs and serving conditions.

## Where to find a result

| Paper | Check | Evidence and entry point |
|---|---|---|
| Table 1; Table 2; Sections 2–3 | Sampling frames, overlap and contracts for five selectors | The historical and follow-up modules below cover Vote-Full and Score-Full. Sys-BIRD reuses the same 132 questions across engine and pairwise tests. The [GradeSQL protocol](new/gradesql-7b/PROTOCOL.md) defines balanced and competitive cohorts. |
| Table 3; Section 3.4 | 7B pairwise judge on 132 BIRD pools | [BIRD replay](measurements/bird/README.md). Cross-group-first Copeland buys 604 calls for G and 916 for R out of 1,129 exhaustive comparisons. The 312-call premium is 51.7% of G's bill and 27.6% of the exhaustive bill. Its 781 ms/question sums measured singleton calls and excludes queueing. |
| Table 4; Section 4 | First-candidate promotion on twelve voting panels | [Voting replay](measurements/systems/README.md) reconstructs both contracts from the same cached outcomes. |
| Figures 3–4; Tables 5–7; Section 5 | GPU batching, native engines and WAN clocks and intervals | [Spider systems](measurements/systems/README.md) and [native BIRD](measurements/bird/README.md). Table 6 reports service clocks and billed SQLs. Table 7 distinguishes paired-round intervals from database-cluster intervals for mean latency. Throughput uses complete timed blocks. |
| Figure 5; Section 6 | Live generation, prepaid service throughput and approximate stopping | [System measurements](measurements/systems/README.md). The 799 ms generation clock uses fresh five-draw Spider pools. The 8.51 ms width-eight prepaid R−G premium uses archived Spider pools. Table 3's 781 ms comes from the separate BIRD judge replay. |
| Section 8; Appendices A–C; Table A1 | Cache reuse, changed SQL, transfer and result shape | [Paid cache construction and memoization](new/lever-cache-purchase/RESULTS.md), [substitution audit](new/snapshot-audit/README.md), [external vote](measurements/README.md) and [result-shape replay](measurements/appendices/README.md). |

**Measured backends and randomization.** GPU batching and live five-draw generation used the RTX 3070 Laptop GPU. The Spider native-engine client ran PostgreSQL 14.20 over loopback and embedded DuckDB 2.0.1 on an M3 Pro with a LAN RTX 3070 verifier. On BIRD, both engines and the verifier shared the RTX 3070 workstation. The BIRD judge used llama.cpp b8088 and a quantized Qwen2.5-Coder-7B-Instruct model. The WAN client ran the MPS verifier locally on an M3 Pro and read SQLite on a remote server. The Spider substitution pairs came from a separate pretrained-verifier timing run on the RTX 5080 Laptop GPU. [BIRD model hashes and bootstrap draws](measurements/bird/README.md) · [System ledgers and generation seeds](measurements/systems/README.md) · [5080 environment](new/lever-5080/recorded/environment.json)

The BIRD-132 and WAN database bootstraps use seed 20261204. For the supplementary held-out order comparisons, the [voting](new/section5/voting/replay.py) and [LEVER](new/section5/lever/resample.py) refits use 20261203. Historical intervals reuse the published [bootstrap draws](measurements/README.md).

In the native BIRD comparison, moving from the two-read cap to full fetching cost approximately 105 ms in extra acquisition per score saved on PostgreSQL and 22 ms on DuckDB. The reference verifier cost was about 39 ms per score in the zero-read arm. Both database-cluster intervals for full-minus-capped latency include zero.

## Archived comparison and stability checks

**Backend and stability checks.** The substituted LEVER pairs came from the RTX 5080 timing panel. On the base Spider images the exhaustive winner ran successfully on 73 PostgreSQL questions and 78 DuckDB questions. Of those, 58 and 73, respectively, matched the complete ordered, typed SQLite result. All 1,710 native-engine service requests satisfied their engine-local contract with failures retained. Applying the stricter repeat-stable, at-most-one-row guard would accept 598/600 PostgreSQL and 592/600 DuckDB base deliveries. [Snapshot and engine checks](new/snapshot-audit/README.md)

**Changing the TableQA interface.** A blank SQL string, valid in SQLite as a zero-column cursor, won 22/32 and 115/160 pools. Requiring positive arity changed the reference winner where an eligible alternative existed. The resulting gaps were one execution in each panel with literal keys, or zero and two with shared token keys. Token sharing alone produced a one-execution gap on the larger panel. [TableQA extension](new/tableqa-extension/README.md)

**Timing and interruptions.** A recorded lid-close interrupted the original Spider 2.0-Lite block for `local356`, whose query approached its ten-second timeout. Four services changed purchases or delivery. The archive retains the original and both replacement blocks. The primary clock uses the final wakeful block, which matched fixed-state replay. Substituting either earlier block or dropping the question left the order conclusion unchanged. [Timing observations](measurements/README.md)

## Run the archived experiments

For the full command above, keep Python assertions enabled. Install NumPy with `python3 -m pip install numpy` before going offline. The entry point checks the SHA-256 manifests, runs each stopping policy on its original ordered slots, compares 99,558 paired billing records against the archived observations, reconstructs the statistical summaries and runs the included follow-up checkers. For each plan row, G and R face the same candidate pool, purchase keys, cache and order.

| Historical selector | Pools and comparisons | Expected result |
|---|---|---|
| Execution voting | 2,147 questions × three sizes, 38,646 paired plan rows | Cold 7B frequency order buys 3,698 executions for G and 3,783 for R. Paying for all 2,147 first executions leaves 1,541 and 1,543 further executions, for totals of 3,688 and 3,690. |
| Flash-SQLite | 540 questions, 4,320 paired plan rows | With a complete cache both targets need 239, 128 and 26 scores on the three panels. The separate cold search solves 488 pools and leaves 52 bounded or over its width cap. |
| LEVER individual scoring | 1,032 questions, 19,358 slots and 6,192 paired plan rows | Shared inputs in prior order cost 2,176 and 2,786 scores. Building the independent complete-result cache required 15,941 distinct database/text executions. |
| External voting | 4,136 panel requests and 50,400 paired plan rows | Strict positive-width eight-draw TableQA with free blank rejection and cold frequency order costs 45/46 by literal or 42/42 by lexical class. The 32 resampled requests reuse questions from the 4,080 public-submission requests. |

`replayed-bills.json` gives exact verification coverage and the cold-cache certificate checks. `summary.json` includes every reported historical count contrast, clustered intervals, clock distributions and the nine deployment comparisons computed by the standalone numerical analysis. For the historical breakdown by the number of earlier unresolved texts, filter `measurements/vote.csv.gz` to `size=7, cache=cold, plan=freq` and count questions by `earlier` (0, 1, or at least 2) and `r_x - g_x` (0, 1, or 2 extra executions). The Flash and LEVER files contain 36 and 100 service observations including their exhaustive references, respectively. The external series contains 248,160 measurements, including same-order noise controls. A timing interval describes the archived hardware and observations. Remeasuring those services yields new durations.

## Follow-up panels

| Module | What is independently checked |
|---|---|
| [Snapshot and engine checks](new/snapshot-audit/README.md) | Independently verifies the 12 original LEVER pairs with different delivered SQL on the same snapshot, their alternate-instance traces, engine outcomes, two dated WTA rosters and a targeted one-row witness. The module also includes commands for rerunning the original strings on publisher images. |
| [LEVER on the 3070](new/lever-cuda/README.md) | The fresh 79-question two-arm clock and an overlapping 20-question same-device acquisition check. |
| [GradeSQL on TACO-US](new/gradesql/README.md) | The historical 1.5B generator / 7B verifier pilot on 58 usable questions. Checks the two pools with competing successful texts, cap and extraction counts, stopping decisions, and scan sensitivity. |
| [GradeSQL on OmniSQL-7B](new/gradesql-7b/REPRODUCE.md) | From the artifact root, run `python3 new/gradesql-7b/review.py --output grade7b-results`. It checks both panels’ estimates, guarded delivery and exact-pool overlap from eight published OmniSQL-7B slots per request. |
| [LEVER on the 5080](new/lever-5080/README.md) | One hundred disjoint questions. Times the exhaustive, answer-preserving and SQL-preserving services independently on one device, preserving their power-state and per-forward evidence. |
| [Spider2 census](new/spider2-extension/README.md) | Current versus historical SQLite accessions, prior exposure and the complete 24-question eligible frame. |
| [TableQA](new/tableqa-extension/README.md) | 160 separately sampled table contents, 1,280 new candidate slots, two frozen enrollment batches and 3,840 billing/delivery observations. |
| [DuSQL](new/third-vote/README.md) | 48 presampled questions, 16 databases ported from the released five-row tables, 12 cold configurations and all 1,152 billed deliveries. |
| [BIRD purchase order](new/bird-purchase-order/README.md) | All 1,534 arrivals, 977 original scalar acquisitions on the 180-request trigger union and independent comparisons under both equality rules. Rebuilds every paired difference, both database-cluster intervals and the prespecified sensitivity analyses. |
| [Second 7B candidate pipeline on Spider](new/dpc-cross-generator/README.md) | Replays the common vote on five prompted Qwen candidates from the DPC release and five OmniSQL candidates for the same questions. |
| [BIRD execution voting](new/bird-vote-transfer/README.md) | Replays execution purchases for result and exact-text delivery on the original 1,534 eight-slot OmniSQL-7B pools, and checks the publisher’s BIRD output convention separately. |
| [BIRD position controls](new/bird-position/README.md) | Reuses the same measurements and recomputes every single-position promotion. Under the guard the 73 triggers cost 167 scores in source order, 187 if the last input goes first, 178.390 in expectation under uniform nonfirst promotion, and 110 if the lone differing result goes first. |
| [LEVER preview-start cache purchase](new/lever-cache-purchase/README.md) | Two physical replicates on one 3070, four policies, three initial stores and 100 previously measured requests. Rebuilds 4,800 purchase paths, verifies all memo returns, prices complete-result acquisition and recomputes the database-cluster intervals. |

The [source-order proposition and proof](math/SOURCE_ORDER.md) characterize how many verifier calls the result contract can save over the text contract when both purchase order and tie priority follow source order. The combined review checks the sharp bounds against 14,007 small partition/score-vector pairs and reconstructs the four rows of the paper’s table on 120 previously scored requests. The resulting counts are in `source-order.json`.

## Rebuild the figures

```sh
python3 figures/rebuild.py --output results/figures
```

The figure entry point uses Matplotlib (reference version 3.10.1) and `rsvg-convert` from librsvg. It produces five main figures and one appendix figure. Figure 1 uses the recorded driver-count example. Figure 2 uses its editable diagrams.net source. Figures 3–5 use the measurements in `figures/figure-data/`. Figure 3 plots latency and overshoot by batch width. Appendix Figure A1 illustrates a three-candidate Copeland tournament. The [reference PDF digests](figures/expected-pdfs.sha256) identify the six figures. Rendering-library versions can change PDF bytes.

## Historical panels with upstream candidate strings

Use `python3 run.py --upstream-candidates-only --output public-results` for the subset whose original ordered SQL comes from a public publisher. It reruns 98,182 historical paired bills. It keeps every OmniSQL vote, every LEVER score comparison, the 512 Qwen and Spider2 Flash pools, and the external 24 Spider2 plus 4,080 two-submission TableQA pools. It omits the 28 Luthor and 32 historical eight-draw TableQA pools, whose exact project-generated strings were not published. The cold Flash audit then solves 480 of 512 and leaves 32 bounded. This optional reconstruction concerns the historical numerical policies. Each newer experiment has its own acquisition and replay entry.

**Reproducing the comparisons.** The historical replay verifies 99,558 paired bills. For a SQL-level check, the [Flash source guide](SOURCE_GUIDE.md#flash-group-verification) gives CPU-only commands for all 480 Qwen/Spider and 32 OmniSQL/Spider 2.0-Lite pools using publisher SQL and database images. They check the full result at every successful slot, including row order and multiplicity, and record failures separately. We used the retained draws to re-execute 28 Luthor and 32 historical TableQA questions. For both panels, the package provides numerical replay, slot hashes and regeneration instructions. Independent SQL execution requires matching strings. The 896 original Luthor strings are excluded from the public archive. The guide identifies the calendar-sensitive Spider 2.0-Lite candidate and distinguishes SQL execution from a fresh verifier forward.

The LEVER preview-start replay reports the timing contribution of two short-preview examples. Q114 and Q160 together contributed 823.423 ms of the measured 1,275.150 ms net complete-fetch saving. Their successful previews each showed one integer zero under several different headings. A service with trusted, snapshot-matched, type-preserving short previews could have certified the rows once the first score eliminated the error candidate on each of these two traces. The timed services treated previews as verifier inputs and required a separate capture for cross-text result certificates. [Counts, score bounds and publisher-level check](new/lever-cache-purchase/README.md)

## What the policies receive

- `tapes/vote.jsonl.gz` preserves candidate positions, multiplicities, native and full-result equality classes, static shape, cache-key equivalence, failure status, the full-vote winner, and the publisher-comparison flag. The stopping policy can inspect measured outcomes only for purchased keys or prepaid entries. The full-vote winner is independently reconstructed and used to validate the output.
- `tapes/flash.jsonl.gz` includes question-local literal and lexical classes for every position, success status, successful native groups, complete-result classes, group representative positions and their measured positive probabilities. The controller opens execution and scoring callbacks as it buys their values. Both the cold finite search and hot exhaustive score enumeration operate on captured outcomes.
- `tapes/lever.jsonl.gz` includes the candidate prior and measured log verifier probability, token and original physical-batch equivalence classes, and the full-result class or opaque fallback. `db_text` permits reconstruction of cache construction costs across requests. No token sequence, SQL, question, result row or model weight is encoded in these inputs.
- `tapes/external.jsonl.gz` retains order, multiplicity, the literal-to-lexical map, visible blanks, static shapes, width, status, row counts and full/native-result equivalence. All 32 eight-sample pools retain their actual lexical mapping. Source/frequency schedules use the original order for ties.
- `measurements/` contains the independent archived bills, duration measurements and cluster bootstrap draws. Its README explains the fields, cache-build charging and inference units. Run `python3 measurements/reproduce.py` to reanalyze these observations by themselves.
- `source/` contains the acquisition, SQL execution and model-scoring implementations. The [source guide](SOURCE_GUIDE.md) identifies direct publisher downloads, immutable revisions, hardware requirements and the two generated-input reconstruction limits. `source/project_observations.py` and `source/project_keys.py` document the numerical projection. A reviewer starts from the included tapes.
