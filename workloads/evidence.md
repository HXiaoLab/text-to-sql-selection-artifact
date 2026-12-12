# Minimum evidence and the work of finding it

[Study plan and amendment](../EVIDENCE_PROTOCOL.md) · [Minimum evidence and scheduling code](evidence.py) · [Independent check](check_evidence.py) · [Table 6](../expected/table-06-evidence.csv) · [Other candidate lists](exposure.md)

The [default replay](../README.md) generates all files. To repeat this part from the artifact root after a full replay, use a new output directory.

```sh
python3 -B workloads/evidence.py --results results --output separate-evidence
python3 -B workloads/check_evidence.py separate-evidence
```

## What the lower bound measures

Take one recorded list, one pairwise judge and one prompt protocol. Keep every candidate, including failures. Reveal complete pairs at unit cost of one or two calls. Leave every unrevealed vote free to favor either endpoint. A subset suffices for R if every completion yields the same SQL after source-order tie breaking. It suffices for G if all possible winners belong to one delivery group. In hindsight one may choose a different minimum subset on each record. An online policy must choose what to reveal next without knowing the outcome.

For one record let b_X be the minimum under contract X. Summing across the 132 lists gives B_X. The excess E_X is the policy's calls C_X minus B_X. The observed difference C_R − C_G equals (B_R − B_G) + (E_R − E_G). The last difference may be negative. With two prompts at 7B on the 67 mixed lists, B_R − B_G is 746 − 622 = 124 calls. Source order uses 92 more calls for R than G. Its excess over the minimum is larger for G.

Both minima can occur along the same sequence exactly when some minimum G subset is contained in some minimum R subset. Prefixes are nested. Conversely, revealing the G subset first and then the remaining pairs of the R subset attains both minima. A single contract may have several minimum subsets, so testing only one arbitrary choice could falsely declare incompatibility.

## Reproduce Figure 2

The [frozen record](../a100/judges/pools.json.gz) for BIRD question 769 has four successful candidates A, B, C and D in source order, with A, B and C in the same group. With the 7B judge and both prompt orders, AB, AC and BC split the points. A, B and C each defeat D twice. All three tie at four points and A wins. The figure uses pair indices AB, AC, AD, BC, BD and CD starting at bit zero.

* The only minimum R mask is 15 (AB, AC, AD, BC). It forces A to four points and no rival can beat A. This requires eight calls.
* The G masks are 20 (AD, BD), 36 (AD, CD) and 48 (BD, CD). Each leaves D at most two points. Each needs four calls. None is a subset of 15.
* [The figure input check](../figures/check_data.py) reads the group and vote records. [The renderer](../figures/examples.py) independently enumerates the possibilities for each of the 64 subsets.

## Enumeration and independent checks

For m candidates use one axis for each of p = m(m − 1)/2 pairs. The pair outcome is the number of votes for its earlier endpoint. Under two prompts both ways of splitting a pair give the same scores. A further axis value stands for an unseen pair. For complete profiles the code sets one winner bit, applying the original tie priority. It takes bitwise unions across outcomes to fill the unseen cells. At most 4^10 cells suffice on this panel. A fixed record then indexes one cell for every one of the 2^p possible reveal masks. This exponential enumeration is an offline measurement for small lists.

[Contet, Grandi and Mengin](https://arxiv.org/pdf/2509.09312#page=6) give a smallest support size for a Copeland co-winner. Here, with a single prompt and fixed tie priority, let n = m − 1, s be the selected candidate's number of wins and a be the number of earlier candidates. If s = n the minimum R cost is n. Otherwise it is n(n − s) + a. Each rival must have n − s revealed losses, plus one for earlier rivals. Revealing every selected candidate win contributes one required rival loss per win when s < n. Each rival can supply its remaining losses from the recorded outcomes. The replay checks this formula on each single-prompt record.

The second implementation ranks candidates by their observed wins plus pending comparisons. It searches subsets in increasing cardinality, using [capacitated matching](../a100/judges/possible.py) for feasibility. It checks all minimum sizes, counts and witness masks, incompatibility flags and the four first stopping times for both contracts. The primary implementation also checks witnesses against [integral flow and score enumeration](../a100/judges/replay.py).

## Reading the CSV files

The default runner writes six files under `results/evidence/`. It never supplies the minima, winner, accuracy labels or future judgments to a scheduler. Only the two original fixed schedules have measured service latency.

- **evidence-lists.csv** has 792 frozen records (132 questions × six configurations) and 6,336 repeated records. Round zero is frozen. Rounds 1–8 are the recorded Full judgments. `R_mask` and `G_mask` are decimal integers for one pair of minimum witnesses, nested if possible. Bit k selects the k-th unordered pair in zero-based lexicographic order. `R_minima` and `G_minima` count all minimum subsets. `equal` indicates equal minimum costs. `incompatible` means no nested choice exists.
- **evidence-totals.csv** groups by prompt protocol, model size, round and stratum. `all` contains all four strata. The `min_R`, `min_G` and `min_gap` columns sum the question-level minima and their difference. The order names are `source`, `cross`, `loss` and `cross_loss`. The last two rank by fewest observed losses, breaking ties by source position, then choose the lexicographically first pair of ranks. The cross versions prioritize pending cross-group pairs. `extra` means excess calls, `gap` means R minus G and `delta` means adding cross-group priority to the corresponding policy. `reversal` marks a positive R change and a negative G change. `opposite` counts individual lists with those two changes for the fixed schedules. `intersection` counts lists with both that property and incompatible minima, an exploratory comparison. The sum of sign flags is not a test of independence.
- **evidence-omit-db.csv** recomputes the frozen totals after leaving out each database. Repeated records and omissions share questions.
- **fixed-controls.csv** retains the earlier within-group, reverse, shuffle and all-success controls. It is the exact Table 6 export of revision `76024febbd08`.
- **exposure.csv** and **exposure-lists.csv** summarize [when the two fixed orders can differ](exposure.md) on additional lists. They contain no new judge outcomes.

The adaptive orders are simple policies. Their call totals do not measure the cost of scheduling, latency at any load or the performance of an optimal online policy.
