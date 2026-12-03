# Reproduction

The small release comprises the acquisition scripts, numeric logs, independent audit and estimate tables. Original SQL, question text, database tables and model files are obtained from their publishers. The earlier 5080 artifact supplies the identical 100-question roster and pinned public-source/environment fingerprints. Historical answers and stored scores never enter a service. Published generator priors and token fingerprints derive from LEVER's noncommercial verification release. [LEVER data and license](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) · [Yale Spider](https://yale-lily.github.io/spider) · [pinned model](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d) · [original verifier](https://proceedings.mlr.press/v202/ni23b.html)

From this directory, the offline estimate reconstruction needs Python 3.10+ and NumPy. Run with assertions enabled. Place verify_paths.py beside audit.py. The checker opens the ZIP, recomputes exhaustive float32 earliest-slot winners, checks every new log probability, every delivered SQL or ordered guarded result, both revisit contracts, the opposite arm order, every dynamic capture/forward path and the bootstrap estimates. project_inputs.py independently rebuilds the released partial-cache and preview-compatibility coordinates from the original archive.

```sh
python3 audit.py records.zip --out checked.json
```

The acquisition uses the companion directory `../lever-5080/`. Required inputs from there are `panel.json`, `scoring.py`, `source/stage.py`, `source/native_helpers.py`, `source/watch.py`, `source/model-files.json`, `source/historical/lever-manifest.json` and `source/historical/lever-tokens.jsonl.gz`. Preserve their relative paths when exporting this study separately. Source ZIPs are the authors' original Spider-Codex verification archive and the Yale Spider database release. For fresh clocks, use an exclusive RTX 3070 Laptop GPU with the versions in the measured environment, sufficient free space, writable private scratch and a readable Windows System event log.

```powershell
$recipe = (Resolve-Path ../lever-5080).Path
$env:PYTHONPATH = "$recipe;$recipe/source"
$env:CUBLAS_WORKSPACE_CONFIG = ":4096:8"
$env:TOKENIZERS_PARALLELISM = "false"
python "$recipe/source/stage.py" --lever-zip downloads/lever.zip --spider-zip downloads/spider_data.zip --model-dir downloads/model --work staged
python -u run.py --work staged --source "$recipe/source" --output fresh
```

The numeric ZIP contains a new exhaustive reference, per-pass service ledgers, cache-build ledgers, clock-integrity records, heartbeat, anonymous GPU samples and device versions. Times include native rendering, tokenization and cache lookups. Constructors that clone the same prepaid state across alternative deployments and clone an isolated revisit state are experimental setup outside the customer clock. Store size is the byte length of serialized keys plus certificate payloads. Materialization bytes count the actual type-tagged length-prefixed cell stream hashed by the collector. Neither quantity represents database pages or Python heap overhead. Costs are milliseconds on one deployment. Another GPU, software stack or OS load can yield different elapsed times. The benchmark records source order and has no user-traffic timestamps.
