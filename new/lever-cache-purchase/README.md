# Buying complete results on the preview-start LEVER service

The 100 requests and 19 databases are the [existing 5080 roster](../lever-5080/README.md). The new study uses an independent exhaustive reference and two interleaved replicates on one RTX 3070 Laptop GPU. Its starting point is the already published LEVER preview and a warm model and local SQLite image. All service measurements and cache builds in this module come from the 3070.

From this directory run `python3 review.py --output results` using Python 3.11+ with NumPy and assertions enabled. It checks the nested numerical manifest, replays 4,800 paid first/reverification paths, verifies 2,400 ordinary memo hits, and recalculates the cluster intervals, tails and acquisition charges. It checks the resulting fields against `summary.json`. The complete reviewer entry point includes this check.

- [Protocol and hardware amendment](PROTOCOL.md)
- [First-stream billing, tail latency, relative purchase timing, example questions and reuse](RESULTS.md)
- [Source reconstruction and eight companion paths](REPRODUCE.md)
- [Release receipt](RECEIPT.md)

## Rounding corrections to the experimental report

The packaged [experimental report](RESULTS.md) incorporates the rounding corrections at revision `dcd5dc0d3e9713aeaa9de19a5f5f8e855ffce1e9`. The partial-cache exact-text p95 is **348.90 ms** (348.9045325 ms), and the full-cache selective-purchase median is **41.75 ms** (41.754975 ms). The second empty-cache stream saved **42.74 ms per 100 requests** under selective purchase versus exact text (42.7393 ms). The first two values come from `summary.json`. The last is the difference between the two summed first-service clocks in `r1a0-services.jsonl` within `records.zip`.

With initially empty complete-result storage, complete purchase processed 1,791 entries including 1,780 SQL executions, saving 14.817 ms per request against exact SQL and 12.751 against capped selective purchase. At those fixed purchase paths the mean-cost tie with exact SQL would require an additional 0.832 ms per executed SQL, and the tie with selective purchase would require 0.723 ms. These ratios reprice the measured operations. Neither constitutes a clock measurement on another deployment.

## Post hoc paired timing distribution

`review.py` also writes `post_hoc_s_minus_u.json` for the first service of each question with an initially empty store. It averages the two physical replicates within each question and policy, then subtracts the capture-all time (U) from the selective-purchase time (S). U finished sooner on 35 questions and S on 65, with no ties. The paired median was −0.465 ms and the mean was +12.751 ms per question.

Across the 100 questions, U saved a net 1,275.150 ms. Public source rows 114, 160 and 809 contributed +461.329, +362.094 and +98.579 ms respectively, together accounting for 72.31% of that **net** saving after losses on other questions. On row 114, in each replicate, S executed zero SQL statements and bought 15 singleton scores. U executed 19 SQL statements and bought one score. The JSON includes both policy means and the signed difference for every question.

## What was already visible in two short previews?

The two largest gains came from `car_1`. Every successful publisher preview in these two pools contains one row, one column and the JSON integer zero. The original serializer takes the first five rows only when the full dataframe has more than five. A successful one-row frame therefore exposes all its rows at the publisher's execution. The measured S policy compared the entire stored preview, including its headings, and could buy at most two missing results. G compares width and cells by position on the measured snapshot and permits different headings. [Publisher's serializer](https://github.com/niansong1996/lever/blob/8173b747e6e1351176fe8ae6e3885db1bc63ab04/execution/spider_execution.py#L22-L29) · [Measured policy](policy.py)

| Source ID | Successful / slots | Distinct heading lists | S / U scores | S / U SQL executions | Mean S minus U |
|---|---:|---:|---:|---:|---:|
| Q114 | 22 / 23 | 8 | 15 / 1 | 0 / 19 | 461.329 ms |
| Q160 | 19 / 20 | 3 | 12 / 1 | 0 / 20 | 362.094 ms |

Counts were identical in both timed passes. These two questions account for **64.57%** of the panel's net saving. The only error in each pool was slot 16 (zero-based). After the first forward, the incumbent's score including its generator prior was −14.8017 on Q114 and −11.8618 on Q160. The respective error candidates' priors, −15.3653 and −13.8435, bound their highest possible scores because verifier log probabilities are nonpositive. All remaining candidates that could win had the same successful positional cells. An application that can establish snapshot identity, row completeness and SQL value types could certify G at that point on these two traces. A five-row preview can hide a suffix, and dataframe conversion can lose SQLite type information. The clocks measure the four original services. The short-preview interpretation has no separate service timing.

The offline review reads [the two publisher projections](short-previews.json) and verifies slot alignment, success and error counts, full-result equivalence, both score bounds, purchases and paired timings against `records.zip`. With a local copy of the [original verification archive](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data), run the following additional check from this module. It verifies the archive and member SHA-256, checks the original SQL and preview fingerprints by slot, and independently counts integer-zero cells and distinct heading lists. It needs Python 3.11 or newer and no model or database server.

```sh
python3 short_previews.py /path/to/lever_verification_data.zip
```

The [acquisition code](run.py) and [numeric records](records.zip) correspond to revision `0c53bf31a860378373731b83a611e2d89ba31053`. The fresh-clock instructions use the relative path to the adjacent companion in this ZIP. Rebuild procedures retrieve original candidates, source databases and weights from their publishers. The distributed input coordinates give hashes, eligibility bits and counts. No raw SQL, question content, model files or SQLite images from this experiment are included.


The full artifact review also writes `latency-by-paid-scores.json`. To inspect that decomposition directly, run `python3 new/lever-cache-purchase/latency_decomposition.py new/lever-cache-purchase/records.zip` from the artifact root. It averages the two physical runs within each question before summing differences in milliseconds (capped policy minus full fetching). The grouping uses actual verifier-call counts on the two paths. No cost model is fitted.

The output `local-price-lines.json` gives the original intercept and SQL-execution slope for each pricing line; `per_sql_sensitivity_ms.json` gives both crossings in milliseconds per extra SQL execution.
