# Buying ordered-result evidence for the individual LEVER service

On the 100 distinct questions in public source order, selective acquisition bought 16 certificates on eight questions, reduced singleton score purchases from 250 to 241, and saved 2.065 ms per question against exact-SQL service (19-database cluster 95% interval 0.347–3.785 ms). Capturing every missing result on demand saved 14.817 ms against exact SQL (2.437–33.711) and 12.751 ms against selective acquisition (0.401–31.728). All measurements start at the published preview, on one warm RTX 3070 Laptop GPU. The stronger complete-capture control recovered its cost during the first 100 distinct requests.

## First stream and acquisition

Each cell uses the paired mean of two complete physical replicates. V counts actual newly purchased singleton forwards per 100 requests. X counts missing literal entries processed, including static guard rejections. The p50 and p95 are over the 100 per-question repeat means. The last column prices the build of the indicated initial store once and compares it with empty-state exact SQL. Negative differences mean lower cost. The intervals resample whole databases.

| Starting store | Policy | Mean ms | p50 / p95 ms | V / X | All-in excess ms/question vs empty R (95% interval) |
|---|---|---:|---:|---:|---:|
| Empty | R exact SQL | 93.545 | 43.65 / 340.67 | 250 / 0 | 0 |
| Empty | C held certificates | 94.698 | 43.18 / 343.91 | 250 / 0 | +1.153 [−0.296, +2.704] |
| Empty | S selective | 91.480 | 42.88 / 363.20 | 241 / 16 | −2.065 [−3.785, −0.347] |
| Empty | U capture all missing | 78.728 | 43.20 / 222.39 | 193 / 1,791 | −14.817 [−33.711, −2.437] |
| Partial | R | 96.410 | 44.04 / 348.90 | 250 / 0 | +5.221 [+1.150, +10.207] |
| Partial | C | 91.411 | 43.06 / 347.31 | 245 / 0 | +0.222 [−3.061, +3.860] |
| Partial | S | 88.627 | 41.71 / 340.54 | 234 / 15 | −2.562 [−5.768, +0.905] |
| Partial | U | 75.531 | 42.31 / 227.78 | 193 / 932 | −15.657 [−36.123, −2.258] |
| Full | R | 94.400 | 46.25 / 343.32 | 250 / 0 | +4.535 [+1.242, +8.971] |
| Full | C | 75.276 | 41.41 / 221.99 | 193 / 0 | −14.588 [−33.342, −2.340] |
| Full | S | 76.518 | 41.75 / 226.27 | 193 / 0 | −13.346 [−33.080, −0.424] |
| Full | U | 74.341 | 41.18 / 202.44 | 193 / 0 | −15.524 [−34.784, −2.968] |

When the store was already available, S−R was −7.784 ms [−13.059, −3.536] in the partial state and −17.882 [−35.944, −5.998] in the full state. S−C was −3.218 [−5.252, −1.047], −2.785 [−5.415, −0.240] and +1.242 [−1.094, +4.299] in empty, partial and full respectively. All three result policies in the full state took identical purchase and output paths. Their elapsed times show the cost and variability of executing the different service implementations.

| Build per 100 distinct questions | Entries | Executed | Successful / SQL error / guarded | Rows / cells materialized | Serialized cell bytes | Key + value bytes (value only) | First / second build ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Partial | 859 | 856 | 753 / 103 / 3 | 18,268 / 23,261 | 271,831 | 277,446 (85,679) | 228.95 / 242.32 |
| Full | 1,791 | 1,780 | 1,554 / 226 / 11 | 35,519 / 41,903 | 498,289 | 579,508 (177,191) | 329.29 / 406.86 |

The 11 guarded literals used LIMIT without an ordering at that level. Partial admission used an outcome-blind hash, yielding 859/1,791 keys. Empty U incurred 331.40 ms of demand capture across 100 requests, including materialization, digest and insertion. Empty S incurred 1.38 ms, materialized 1,786 typed-cell bytes and wrote 4,724 serialized key/value bytes. In the partial state S spent 10.48 ms on 15 entries and U spent 129.29 ms on 932 entries. The warm store is in memory. The byte measures exclude interpreter object overhead and SQLite pages. Whole-service clocks include lookup, rendering, tokenization, inference, fallback and delivery. Setup is charged equally to alternatives receiving the same initial state. No timing from the earlier 5080 study enters the estimates.

Eight requests changed S's score acquisition path relative to empty C, ten relative to partial C, and zero relative to full C. They changed the actual SQL on one, two and zero requests respectively; all substitutions returned the verified complete result. In the empty state all eight eligible purchases closed their proof. The two-entry cap prevented purchase at least once on 90 questions and preview incompatibility did so on 21; these sets overlap. The complete-capture policy changed the score path on 26 questions and delivered another literal on 12. The empty S tail was longer than R's in this sample.

Public source row 300 illustrates why a five-row preview needs a full check. S executed two candidate literals and materialized 15 rows and 576 encoded cell bytes per literal. The ordered results agreed, and S saved the one verifier call C needed. On row 982 S delivered slot 0 following two complete, equal three-row results; R paid a score and delivered native slot 1. On row 237 the two empty visible previews became certified empty by actual SQL executions. The benchmark and SQL/output guards establish correctness on the fixed database image.

## What repeats buy

Public row 17 in concert_singer was the first chronological request. From the empty store the two-repeat mean initial R/C/S/U services took 72.882/69.628/3.099/1.891 ms. S paid for two complete one-row results and U processed three literals. Both avoided the two forwards R and C bought. Mean ordinary memo lookups on that request took 0.038/0.035/0.020/0.020 ms. This timing describes this input, including its actual returned value and ordering.

The 100-question stream had 100 distinct question texts, zero cross-question score hits and zero repeated final-request keys. Fourteen literal/image keys occurred on a second question. Empty U reused those 14 entries. Every one of the 2,400 experimental same-request memo lookups returned the previously delivered SQL. Their means ranged from 0.088 to 0.093 ms per request across the 12 deployments. A genuine repeat under ordinary memoization incurred the same lookup mechanism in all arms. The source provides no arrival times or frequency estimate for repeat business.

In a separate actual revisit, verification was explicitly required again with prior certificates retained and final outputs and scores unavailable. In empty-start R/C/S/U, that second pass cost 94.288/93.343/89.518/75.182 ms per request and purchased 250/250/240/193 forwards per 100. Empty S bought one further certificate for source row 634, so only its measured H=1 and H=2 are reported. For empty U the observed H=2 total difference from empty R was −33.924 ms per original question [−69.626, −10.994]. For partial S this difference was −9.996 [−15.884, −4.065]. Conditional grid projections relative to empty R first favored partial C at H=8, partial S at H=2, all three U placements at H=1, and full C/S at H=1. Empty C never crossed through H=128. The grid holds the revisit price fixed after the first verified revisit when it added zero entries. Against the strong empty U control, full prepayment followed by C differed by +0.229 ms per original question [−2.516, +2.541] in the first stream and +0.257 [−3.345, +3.432] over the two measured certificate-only visits. Both complete-capture placements broke even against empty R in the first stream. Their head-to-head timings leave the choice between prepayment and on-demand capture unresolved. The observed memo lookups supersede re-verification whenever serving allows them.

## Self-review and independent checks

The full 100-question, 19-database reused roster contributed 1,870 slots. The publisher supplied 1,641 tabular previews (zero to five rows) and 229 string/error previews. The persistent score cache keyed on complete token vectors across questions. The held-back reference took 1,440 new same-device singleton forwards over all per-question distinct inputs. Its tokenizer fingerprints matched the pinned LEVER source for every slot. Independent ordered materialization used a second row representation that distinguishes SQLite TEXT from BLOB. The offline verifier separately reconstructed all 4,800 first/reverification purchase paths, scores and output contracts, the full preprocessing mask, and all 2,400 memo deliveries. Raw ledger digests and cached aggregate sizes are in the release.

Two complete reverse-order replicates required zero replacements. The maximum bracketing heartbeat gaps were 0.507 and 0.501 seconds. Windows reported no sleep or wake transitions; 114 GPU samples contained no recognized competing compute runtime, and utilization ranged from 1% to 48%. The two replicates' empty S savings were 370.33 and 42.74 ms per 100 questions. The bootstrap resamples the 19 databases, conditional on these two replicate clocks. It cannot quantify long-run hardware-load variability. Reusing a published, previously measured panel limits transfer conclusions. SQLite ran against local immutable images with warm OS/database caches. A publisher that captures complete results while initially generating previews has a different cost boundary. This trial measures the individual-candidate verifier and the literal/guarded ordered-result fidelity of its output. No claims about SQL semantic correctness, native group marginalization, production recurrence, or speedups on another device follow from these clocks.
