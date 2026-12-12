# A100 evidence

Run each module from the artifact root with Python 3.11 or newer, NumPy and assertions enabled. Use a fresh output path. The commands below replay recorded observations on CPU. They require no model weights, inference server or running database.

```sh
python3 a100/judges/paired_replay.py --output results/a100
python3 a100/judges/replay.py --output results/a100/judges.json
python3 a100/pairwise/replay.py --output results/a100/pairwise.json
python3 a100/quality/replay.py --output results/a100/quality.json
python3 a100/pointwise/replay.py --output results/a100/pointwise.json
python3 a100/engines/replay.py --output results/a100/engines.json
```

| Module | Evidence |
|---|---|
| [Judges](judges/README.md) | Frozen Copeland decisions, EX and eight rounds of five service arms for each model size and prompt protocol on 132 BIRD questions |
| [Knockout](pairwise/README.md) | Source order with the same 32B judgments and one prompt order |
| [Quality](quality/README.md) | GradeSQL, LEVER and BIRD voting, including EX coverage, work at entry and the guarded order comparison |
| [Pointwise](pointwise/README.md) | Verifier score checks, SQLite retrieval, batch widths and five-draw generation |
| [Engines](engines/README.md) | PostgreSQL and DuckDB retrieval with LEVER on Spider and BIRD |

Full evaluates all eligible inputs of the selector. R certifies the winning SQL and G certifies its result group. Each module counts its own unit of work. Compare times within a workload, model and prompt protocol. Repeated rounds use the same questions.

The recorded server used an NVIDIA A100 PCIe 80 GB. The [model manifest](models.json) gives upstream revisions and file digests. The optional projection scripts document how the authors converted the original records to public inputs. They require source records outside this distribution. All inputs for the replay commands are included. For a new measurement, [rebuild the inputs](../source/rebuild/README.md) and use the [acquisition guide](../acquisition/README.md). The paired replay holds each Full record fixed. Table 10 compares separate invocations.
