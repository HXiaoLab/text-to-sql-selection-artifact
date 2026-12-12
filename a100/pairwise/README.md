# Source-order knockout

Run from the artifact root with a fresh output path.

```sh
python3 a100/pairwise/replay.py --output results/a100/pairwise.json
```

The 32B knockout uses one prompt order on the same 132 BIRD questions as [Copeland](../judges/README.md). The replay reads the recorded judgments in [pools.json.gz](../judges/pools.json.gz). Pair indices follow source order among distinct SQL candidates.

Start with the first candidate. Compare the incumbent with each remaining candidate and retain the winner. Full and R need every comparison. G stops when the incumbent and all remaining candidates share a result label. The replay continues to the end to verify that label.

The output field `32B.canonical.bills.knockout-source` reports 473 judge calls for Full and R and 357 for G. Of the 116 extra R calls, 80 occur on questions where G can stop at entry.
