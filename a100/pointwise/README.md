# Verifier scores, SQLite retrieval and generation

Run from the artifact root with a fresh output path.

```sh
python3 a100/pointwise/replay.py --output results/a100/pointwise.json
```

## Score checks

- `lever` joins singleton and native FP32 log scores to the archived Spider priors, result labels and input keys. The first source occurrence supplies each shared verifier score. Of 19,358 slot scores across 1,032 questions, 12,259 differ between layouts. The Full winners, delivered slots and score sequences agree. R and G require 2,786 and 2,176 verifier scores.
- `controls` checks 479 GradeSQL inputs on 80 balanced and 40 competitive Spider questions. Using the first-token Yes/No score in place of native decoding changes 58 winning SQLs and five results. The separate Flash-SQLite layout check covers four pools and 12 representatives. The 540-pool comparison uses the archived Flash tape.
- `prepaid` checks the score sequences and SQL hashes against the snapshot audit. In each pass over 100 Spider questions, the R and G paths differ for 26 questions and the delivered SQL differs for 12.

## Timing

The `batch` sweep includes rendering. Each width (1, 2, 4, 8 or 16) and policy has 200 observations from two passes over the same 100 questions. The replay checks selected candidates, score sequences and the additional scores charged beyond the earliest sequential stop.

| Code | Starting state and policy |
|---|---|
| PG, PR | Complete results available, G and R respectively |
| R | Preview only |
| S | Capped |
| U | Eager |

Times are ms per request. Verifier scores, reads, launches and excess scores are per 100 requests. Positive `S_minus_U_ms` favors Eager. Each paired contrast first averages the two passes, then resamples 19 whole databases with replacement 10,000 times using NumPy seed 20261202. Arrays give the estimate and the 2.5th and 97.5th percentiles. Each `extra_ms_per_read` draw divides aggregate Capped minus Eager time by aggregate Eager minus Capped reads.

The `generation` panel uses five draws with BF16 Qwen2.5-Coder-7B-Instruct and vLLM 0.11.1. Of 455.15 ms per request, 431.12 ms went to generation.

[export.py](export.py) documents the projection of the original records into numerical inputs. The [source digests](data/source-sha256.json) identify those records.
