# RTX 5080 Laptop GPU timing receipt

All 100 preregistered requests produced two timed Full, two timed G and two timed R deliveries on the same GPU. The 19 represented databases contribute 1,870 source slots and 1,440 distinct per-request token sequences. The 100 independent reference services bought 1,440 scores and took 37.54 seconds. The service arms ran after that request's independent reference with empty score caches. Each output was an original candidate SQL. All 600 deliveries passed their assigned literal or complete-result check.

| Service | Requests | Real forwards | Mean ms/request | Within-arm absolute repeat gap, p50 / p95 ms |
|---|---:|---:|---:|---:|
| Full exhaustive | 200 | 2,880 | 372.45 | 10.68 / 79.83 |
| G, preserve complete result | 200 | 386 | 49.48 | 1.56 / 10.01 |
| R, preserve selected SQL | 200 | 500 | 64.00 | 2.34 / 13.01 |

| Paired question contrast | Mean ms | 95% database-cluster interval, ms | Median / p95 paired ms |
|---|---:|---:|---:|
| Full − G | 322.98 | 263.39 to 389.25 | 233.97 / 946.16 |
| Full − R | 308.46 | 250.07 to 374.57 | 196.67 / 947.90 |
| R − G | 14.52 | 5.42 to 28.80 | 0.55 / 50.80 |

The two adaptive services followed different purchase paths on 26 questions. On 12 questions G delivered different literal SQL with the reference's complete result. Full took more time than G on 100 of 100 questions and more than R on 97. R took more time than G on 64. Full − G and Full − R were positive in all 19 database-level means. R − G was positive in 17. Across each arm's two repeats the R−G premium was 114 forwards. No recurrence of these quantities on another hardware configuration is assumed.

## Comparison with the earlier capture

All 100 fresh exhaustive winning slot indices match the archived full-selector winning indices. One voter_1 request at zero-based public source row 696 accounts for both changed output classes among 1,870 positions. Two candidates that previously returned 305 rows failed during the fresh SQLite capture and received literal-only classes. The capture stored the SQLite error category; the detailed engine error text was not retained. All three fresh services selected slot 10 on both repeats. The exhaustive ranking puts the changed slots 30th and 24th. For both G and R the only purchases were slots 16 and 10. Replacing the fresh result classes with the historical capture in offline replay leaves both the paid path and selected slot unchanged for G and R on every question.

| Zero-based slot | SQL SHA-256 | Historical columns × rows | Fresh capture |
|---|---|---|---|
| 22 | f89e708ade7191e5a992505e26a352c8d6cd1f5899cb4e402421bddb41ffe34d | 2 × 305 | SQLite execution error |
| 28 | 8e465f797ad51a432563d0497ef264d0385df26548137f2f8796e22e9ab8bb8d | 1 × 305 | SQLite execution error |

## Timing integrity and scope

The GPU clock uses deterministic binary32, CUDA 12.8 and PyTorch 2.8.0+cu128 on an NVIDIA GeForce RTX 5080 Laptop GPU with compute capability 12.0, driver 617.42. Transformers 4.57.6, tokenizers 0.22.2, pandas 3.1.1 and SQLite 3.49.1 were observed. CUDA autocast, matmul TF32 and cuDNN TF32 were off. Model startup took 2.20 s and the warmup 15.92 s. Total preparation of all 100 questions took 1.06 s, including 0.30 s of SQLite capture and 0.73 s of rendering/tokenization. The 1,641 successful and 229 error slot observations were retained.

The independent heartbeat covered the full clock with 275 samples. The worker's timed acquisition window was 2026-12-02 04:11:15.686 through 04:13:32.791 UTC. The maximum gap bracketing a measured question was 0.505 s. The Windows System channel was readable and contained zero registered sleep, resume or clock-adjustment events in this window. All 100 initial question blocks passed the wall/monotonic and heartbeat checks; replacements numbered zero. The GPU was in P0 before and after the run, at 65°C and 77°C respectively. Full per-service and per-forward elapsed measurements, raw heartbeat pairs, block boundaries and the independent power-event result are included under recorded/.

The roster excludes the earlier 20 MPS and 79 RTX 3070 Laptop GPU questions. There were 933 remaining requests in the 1,032-question public frame. real_estate_properties had no unused request. The first pass contributed 95 requests in 19 databases and filling by global hash order added five. The 5080 estimates constitute a separate backend-and-panel observation. The paired intervals resample the 19 observed databases with replacement and preserve all requests and both arm repeats in each draw.
