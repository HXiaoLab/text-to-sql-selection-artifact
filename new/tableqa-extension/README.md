# TableQA eight-draw external validation

**Frozen voting replication, Appendix A.2.** CUDA and MLX identify the two historical candidate sources. The reviewer command replays execution counts on CPU. [Recorded generation settings](generation-environment.json) describe source provenance only. The [A100 service measurements](../../a100/README.md) are separate.

The 160 new CUDA questions use 160 distinct table-content clusters. With the earlier 32 MLX questions, coverage reaches 192 source questions and 176 clusters. Use the offline checker below from any working directory. See [Results](RESULTS.md) for per-stage tables and uncertainty, [Protocol](PROTOCOL.md) and [Amendment](AMENDMENT.md) for the enrollment rules, and [Source reconstruction](REPRODUCE.md) for publisher downloads and fresh CUDA generation. Fresh candidate regeneration can be compared against both released seals with compare_generation.py. It reports every changed completion or SQL hash by source ID and slot. All distributed data are numerical measurements or content hashes.

```sh
python3 /path/to/tableqa-extension/review.py --output /path/to/empty-results
```
