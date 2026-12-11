# A100 pointwise scores, SQLite, and live generation

Run from the repository root with Python 3.11+ and NumPy. Assertions must be enabled.

```sh
python3 a100/pointwise/replay.py --output pointwise.json
```

This offline check replays numerical scores and aggregates measured clocks. It does not download models or require a GPU. The recorded hardware was an NVIDIA A100 PCIe 80 GB. See [source hashes](data/source-sha256.json) for the input archives. The vLLM generation panel comes from the completed retry. All other A100 observations here come from the full run.

## What the command reconstructs

| Output | Inputs and interpretation |
|---|---|
| `lever` | Joins new per-slot singleton and native FP32 log scores to [historical labels and priors](../../tapes/lever.jsonl.gz) by zero-based question index, then uses the [published shared-input certificate](../../policies/individual.py). For each layout, the first source occurrence supplies the score of a shared token key. Across 1,032 pools, 12,259 of 19,358 slot scores change between layouts. The winner, delivered slots, and purchase paths agree. The G/R bills are 2,176/2,786 in both layouts. |
| `controls` | Replays 479 GradeSQL inputs on 80 balanced and 40 competitive Spider questions. Native scores and the separate first-token Yes/No control use the same eligible tiers and source priority. Replacing the native score changes 58 SQL texts and five results. The A100 Flash-SQLite layout check covers four multi-group pools with 12 representatives. The 540-pool contract comparison uses the [archived Flash tape](../../tapes/flash.jsonl.gz). |
| `prepaid` | Checks 600 prepared-input services on 100 Spider pools in two passes. Each pass has 26 different purchase paths and 12 distinct SQL substitutions. For each substitution the program checks both selected slot indices and SQL hashes against the [snapshot audit](../../new/snapshot-audit/manifest.json). R minus G averages 13.89 ms. |
| `batch` | §§5.2–5.3, Figure 6 and the SQLite row of Table 6. Each width and policy has 200 clocks including request rendering. The sweep checks the slot labels, score-order prefixes, and recorded sequential stop against the charged overshoot. `PG` and `PR` are prepaid G and R. `R` means preview-only Zero. `S` caps reads at two and `U` fetches upfront. Each clock is per request. Paid scores, reads and overshoot are per 100 requests. |
| `saturation` | Dense A100 sweep, separate from within-question batches. Sum timed forward durations and divide by all scored inputs. At widths 8 and 16 this gives 5.22 and 4.62 ms per input. The prepaid G sweep issues 88 and 82 launches per 100 requests. |
| `cache` | Two passes over 100 pools per starting state and policy. C only uses available certificates. Build overhead beyond per-question work is spread uniformly. Projected totals compare first visit plus build plus H−1 repetitions of the measured revisit with empty-cache Zero. Only the first two visits were timed. A separate memo lookup directly returns the stored final SQL. |
| `generation` | §5.2, selection in the full request. Live Qwen2.5-Coder-7B-Instruct BF16, vLLM 0.11.1. The five-draw clock is 455.15 ms on average, including 431.12 ms of generation. P95 components interpolate the same two requests bracketing the total P95. |
| `open_loop` | A100 LEVER at width four, with arrivals set at 50%, 90% and 120% of measured prepaid R capacity. The P95 includes queueing from the scheduled arrival. Throughput divides the number completed by both drained block durations combined. |

## Comparing two batch-width-one clocks

The separate prepared-input service averaged 49.80 ms for G. The batch sweep measured 74.78 ms for prepaid G at width one. Both charged 386 scores in identical order across 200 requests. The sweep starts before rendering and tokenization, while the prepared-input service starts after preparation. The trials also use different run orders and scoring timer boundaries. The 24.99 ms difference includes 10.12 ms of input preparation and 14.72 ms of difference in the measured scoring spans. Do not interpret this as an effect of changing batch width.

## Intervals and evidence boundaries

For the 100-question Spider panel, each paired contrast uses two passes per question, then resamples the 19 databases with replacement 10,000 times using NumPy seed 20261202. Three-element arrays give the point estimate and the 2.5th and 97.5th percentiles. For the extra-cost threshold, each draw divides summed S minus U time by summed U minus S read counts. The unit is additional milliseconds per SQL above measured SQLite execution cost.

The current figure uses the replayed paired database intervals. A separate historical allowance comparison is retained in the output. The original headroom resampling indices were unavailable. [Reported headroom](reported-headroom.json) preserves the rounded estimates from the earlier sweep summary. The independently seeded replay matches every reported point estimate at its displayed precision and the direction of both interval endpoints. For width one, the fresh interval is [0.094, 1.744] ms versus the reported [0.087, 1.786] ms. The output keeps the two series separate.

The compressed JSON Lines files contain numerical observations, question-local equality labels and selected SQL hashes. Database names are replaced by stable numeric clusters. [The projection script](export.py) checks recorder receipts and prepares these files from the two original recorder ZIPs and the GradeSQL reference file. Those private bundles include inputs or runtime metadata excluded from this release. The projection is for provenance. All inputs needed for the offline replay are already in the repository.
