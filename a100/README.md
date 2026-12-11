# A100 evidence and fidelity checks

The local live studies used NVIDIA A100 PCIe 80 GB hardware. Run `python3 run.py --a100-only --output server-results` from the repository root. This command verifies recorded evidence on CPU with Python 3.11+ and NumPy. The files below are written under `server-results/a100/`.

| Report | Measurement and role |
|---|---|
| [judges.json](judges/README.md) | Primary vLLM judge experiment for Tables 4, 5 and 9. Qwen2.5-Coder-Instruct 7B, 14B and 32B, one or two orientations. Eight paired rounds per setting over the same 132 BIRD pools. Includes frozen pruning, EX, in-run certificates and independent reference comparisons. |
| [quality.json](quality/README.md) | BIRD GradeSQL census, 7,895 distinct top-tier scores on 1,534 questions. Rebuilds entry and contested bills, execution accuracy, gold coverage, Spider controls and the common 132-pool baselines. The attached vote, Flash and LEVER gold inputs also use historical evidence. |
| [pointwise.json](pointwise/README.md) | LEVER re-scoring, 120 Spider GradeSQL checks, four Flash checks, 100 Spider pools for batching, SQLite acquisition, shared service and fresh generation. Includes the separate dense-input sweep. |
| [engines.json](engines/README.md) | PostgreSQL and DuckDB on original tables, 132 BIRD and 100 Spider questions. Two passes and three policies give 2,784 deliveries. |
| [pairwise.json](pairwise/README.md) | Original single-orientation reference and knockout in Table 2. Its earlier two-pass serving controls are kept separate from the eight-round clock and drift estimates. |
| [plot-data.json](../figures/README.md) | Inputs for Figures 3–6 reconstructed from the four primary reports and checked against the paper. |

The [model manifest](models.json) gives upstream revisions and weight digests. Numeric projections preserve question-local result classes, paid work and measured durations. Extraction scripts document the conversion from original returns for authorized custodians. The replay requires only the public inputs. It never launches an inference server.

Each judge size has its own reference. The one- and two-direction configurations also use different offered loads. Pair arms within a configuration. Database intervals resample whole databases, while paired-round intervals resample entire rounds on the same questions. Neither treats the eight repetitions as fresh independent test questions.

The [remote SQLite experiment](../measurements/systems/README.md) used a local M3 Pro verifier and is outside this directory. Historical replay, new forwards and repeated clocks have distinct provenance. In particular, the fresh Flash check covers four pools. The 540-pool score comparison uses the historical tape.
