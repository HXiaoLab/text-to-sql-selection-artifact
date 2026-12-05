# LEVER scoring policies and winning result shapes

From the artifact root, run the following command with Python 3.10 or newer and an empty or new output directory. It uses the standard library and runs offline.

```sh
python3 measurements/appendices/review.py --output appendix-results
```

## Supplementary LEVER scoring policies

The replay starts with the 1,032 questions, 20 databases, 19,358 candidate slots and 14,213 distinct within-question score inputs in `tapes/lever.jsonl.gz`. For each held-out database it refits both models on the other 19 databases. It gives each policy the candidate priors and class labels at entry and reveals a recorded score when the policy purchases its key. For a shared key it uses the first recorded verifier score. The experiment charges each purchased key once per question.

The fixed and adaptive policies share the same fitted three-bin score model, the same first purchase and the same blocks of four keys in descending generator-bound order. The fixed policy precomputes its order. The adaptive policy can use each paid score to reorder remaining keys in the current block. The second comparison permits zero, one or two paid prefix scores before a fitted router chooses one of six continuation rules. Each prefix score is reusable, and the certificate can stop the request at entry or after any purchase.

| Delivery | Fixed | Adaptive | Zero probes | Up to one probe | Up to two probes |
|---|---:|---:|---:|---:|---:|
| Guarded result (G) | 2,156 | 2,140 | 1,896 | 1,898 | 1,921 |
| Exact SQL (R) | 2,786 | 2,786 | 2,786 | 2,786 | 2,786 |

`lever-bills.csv` contains the five held-out bills per question and contract. `lever-summary.json` gives the totals. Each of the 10,320 routes must match the original purchase keys in order and the delivered slot. The replay also verifies every fixed preorder, each probe-prefix length and selected rule, the first certifying prefix, and equality with the exhaustive winner under the requested contract. A purchase counts one archived score lookup. These results characterize the captured candidate pools and verification scores. New inference, answer quality on a fresh dataset and wall-clock latency require separate measurements.

### Provenance of the LEVER receipts

`lever/receipts.jsonl.gz` contains a numerical projection of the two original decision ledgers. In each line, `question` is the public one-based tape ID, `cluster` is the tape's database number and `winner` is the zero-based exhaustive slot. Under each contract, `model` contains the full fixed order, followed by the realized fixed and adaptive `[path, slot]` records. The three `probes` entries give `[paid prefix length, rule ID, full path, slot]` for depths zero through two. Paths use question-local key IDs. A rule ID of −1 marks a certificate before lock. IDs 0–5 denote bound order, source order, G-challenger, R-challenger, G-minority and R-minority, respectively. The projection functions are in `lever/records.py`.

| Original numerical source | Protocol commit | Decision-ledger commit | SHA-256 of original compressed decision ledger |
|---|---|---|---|
| `topics/lever-adaptive-all/decisions.jsonl.gz` | `f0801cec834a02bddca5b6845c76fab60660c160` | `5f87ac5d901bcb5d97bdca1f93fa5b1c700d3a56` | `f4e0fac0d9725dd0e655bb999420ac23884ab1826673eec05ef81e91a35be04e` |
| `topics/lever-probe-lock/decisions.jsonl.gz` | `e8e687405cec86ba4134ed9107d68f736dec68a0` | `c23d434ec7a5ec22a994e627340cd79f8acde88e` | `ad56d34187c0a5110f90666e9aaedd24ae4eef57d3ff9095ab07a6e8a16a5272` |

The planner, score model and routing implementation come from those study versions. The replay supplies the package's existing six-rule LEVER implementation and writes to the selected output directory. The packed receipt contains public numerical identifiers only.

## Appendix C. Result shapes

`result-shape/table-a6.csv` gives the positive-gap count and total question count for each exhaustive winning shape. The replay reconstructs the cold, frequency-first voting comparison for Spider and BIRD and the generator-bound, shared-key comparison for LEVER. It checks the archived purchases while rebuilding the shape categories. The exhaustive winner can be known only retrospectively. Zero delivered rows and all candidates failing have their own categories. A printed dash corresponds to an empty stratum with counts 0/0.

The last row is 77/2,147 for Spider vote, 78/1,534 for BIRD vote and 260/1,032 for LEVER. Question-level observations, shape counts, database summaries, independent voting checks and GradeSQL comparisons are under `result-shape/vote/` and `result-shape/scored/`. The code recomputes from the packaged observations, including recorded row counts, arities and equality-class IDs. It requires no database images or original SQL.

`shape/` uses the two voting and two scored-panel analysis scripts from the original `result-shape-audit.zip`, SHA-256 `0c619e3e2519c37c0c15f352f54046f4cf1f2d0dff74a7703f0350ed5532387e`. The manuscript reports this result in Appendix C, Table A1. The source supplement used `table13.csv`, and the runner retains `result-shape/table-a6.csv` and its historical console label for compatibility. The runner compares the complete inventory of 14 regenerated outputs, including the table, to the original file digests in `shape/reference.json`. The table contents and digest use the original CSV column names and line endings.
