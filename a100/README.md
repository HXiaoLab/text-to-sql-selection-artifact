# A100 evidence

The three modules cover measurements on an NVIDIA A100 PCIe 80 GB. From the repository root use `python3 run.py --a100-only --output server-results` with Python 3.11+ and NumPy. Each module can also run separately.

| Module | Coverage | Unit of comparison |
|---|---|---|
| [Pointwise](pointwise/README.md) | LEVER re-scoring, Flash and GradeSQL checks, 100 Spider pools for batching, cache builds and serving | Candidate scores, paid launches, reads and request clocks. Prepared-input and rendering-inclusive clocks have different timing boundaries. |
| [Native engines](engines/README.md) | 132 BIRD and 100 Spider pools on each of PostgreSQL and DuckDB, two passes and three policies | 2,784 engine-local deliveries, paired by pool within engine and pass |
| [Pairwise](pairwise/README.md) | The same 132 BIRD pools, three Qwen2.5-Coder sizes and both prompt orientations. Online vLLM runs use the canonical orientation. | 1,129 pairs per model and orientation. 150 service blocks, 19,800 deliveries in total. |

The [model manifest](models.json) records exact upstream revisions and file digests used by the recorder. The modules expose numerical projections and source-archive hashes. The public replay recomputes bills, decisions and statistics from recorded observations. Original server archives, model files, raw SQL, prompts and private environment logs are excluded. Projection scripts document how the public ledgers were produced for custodians of those inputs.

A database-cluster interval describes variation across the observed database mix. Repeated timings of the same questions remain paired. The two-run means in the pairwise module retain each run's latency so that run-to-run variation is visible. The pointwise and pairwise notes distinguish independently regenerated interval endpoints from the rounded values in the paper.
