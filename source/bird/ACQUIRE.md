# Acquiring fresh engine observations

The default numerical replay needs Python 3.11+ and the enclosed labels. Original SQL acquisition additionally requires the two upstream archives and private scratch storage. Input assertions check the eight ordered slot fingerprints and each original image. Never publish the acquired SQL, questions, database rows or images. BIRD announces CC BY-SA 4.0 for its benchmark. The authors' predictions and individual databases have separate terms. [BIRD](https://bird-bench.github.io/) · [OmniSQL release](https://github.com/RUCKBReasoning/OmniSQL/tree/a66d732010c89fac4353488d1c59e0b06f92b742/OmniSQL_prediction_results) · [Original images](https://huggingface.co/datasets/seeklhy/OmniSQL-datasets/tree/e1db8bb10ef11f92eacd8d87801d716ba0e9e9be)

The [input manifest](inputs/sources.json) pins the prediction and database files. The [roster](inputs/roster.jsonl) and [capture](inputs/evidence/capture.json.gz) supply question identifiers, SQL digests and execution records. The earlier [600 questions](historical/arrivals.jsonl.gz) and [cached executions](historical/cache.jsonl.gz) are needed to reconstruct the acquisition. The staging script checks both uncompressed byte streams against the original SHA-256 pins before reuse. An eligible legacy record needs a positive statically recognized width, an exact cardinality witness for its set digest, matching row counts on the original archived execution, a below-limit work count and duration and a stable query. This acquisition verifies each reused observation on the single capture engine and repeats any affected pool. Clock queries and unordered LIMIT are ineligible for reuse. The acquisition performs a separate bounded run for each distinct formatted text beyond the raw pool. The 10s native-path retry removes the additional VM and returned-row ceilings.

Run the following from a dedicated private working directory. Set `ART` to the absolute path of the artifact root. The commands use the supplied numerical arrays and retrieve original predictions, code and databases from their publishers. Use CPython 3.11.9, SQLite 3.45.1 and sqlglot 30.31.0 to match the capture environment. Ten-second timeouts depend on machine load. The published numerical tape freezes the observed decisions for replay.

```sh
SRC="$ART/source/bird"
PRIOR="$ART/source/bird/inputs"
LEGACY="$PWD/legacy"
mkdir -p "$LEGACY"
gzip -dc "$SRC/historical/cache.jsonl.gz" > "$LEGACY/cache.jsonl"
gzip -dc "$SRC/historical/arrivals.jsonl.gz" > "$LEGACY/arrivals.jsonl"
python -m pip install sqlglot==30.31.0
python "$SRC/stage.py" --prior-artifact "$PRIOR" --legacy "$LEGACY"
python "$SRC/capture.py" --workers 3
python "$SRC/validate_cache.py"
python "$SRC/validate_cache.py" --repair
python "$SRC/capture.py" --workers 3
python "$SRC/publisher.py"
```

The upstream vote and formatter functions are loaded verbatim from two verified publisher source files. The audit supplies the measured result-set classes in shuffled completion order, lets the original implementation sort them back, and hashes the complete selected text for each interface. These selector hashes and all per-question measurements are retained in the numerical package. The published-vote array has its own hashes, compared only after acquisition in original arrival order.
