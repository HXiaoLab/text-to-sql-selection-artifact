# Three physical LEVER services on one RTX 5080

Full pays for a fresh score for every distinct verifier input. G can stop once all possible winning slots have the same complete result as its returned SQL. R can stop once all possible winners have the same literal SQL. The upper-bound rule uses the model's nonpositive log-probability, the generator prior and the first-slot tie convention. All three services receive the same precomputed database outcomes and tokenizer inputs. Each starts with no paid scores, and each delivers one actual candidate SQL. An independent exhaustive pass orients the scoring check. The separately timed Full service pays for its own forwards and selection work each time.

## Offline analysis

Use standard Python 3.10+ with assertions enabled. The reviewer program verifies SHA-256 on every distributed member, reconstructs the original 100-request roster, and replays every observed selection and paid path. It checks the exhaustive ranking, selected literal/result identity, score agreement, three-arm crossover, power events and heartbeat gaps. It reports all paired differences in milliseconds, database-cluster intervals, and repeat noise. It operates on ordered slot identities, measured probabilities, anonymized result classes and external elapsed-time receipts.

```sh
python3 review.py --output results
```

## Public source and fresh acquisition

The authors' public Spider-Codex verification data contain source programs, generator priors, rendered program information and author-side execution results. The numeric release replaces strings with digests, includes generator priors from that noncommercial archive, and adds the experiment's own direct measurements. Obtain the data under CC BY-NC 4.0 from the LEVER authors. Obtain the Spider database images at Yale under the publisher's stated CC BY-SA 4.0 release terms. Download the Hugging Face Spider-Codex model revision 3b7e3f57eddbea4591cb77bce1a0bdaedc29445d with pytorch_model.bin, config.json, tokenizer_config.json, special_tokens_map.json and spiece.model. stage.py checks the archive, image, tokenizer and model hashes. Original programs or rows need not be redistributed to use this route. [LEVER code, verification data and licensing](https://github.com/niansong1996/lever/tree/8173b747e6e1351176fe8ae6e3885db1bc63ab04#data) · [Ni et al., ICML 2023](https://proceedings.mlr.press/v202/ni23b.html) · [Yale Spider data](https://yale-lily.github.io/spider) · [LEVER T5 model](https://huggingface.co/niansong1996/lever-spider-codex/tree/3b7e3f57eddbea4591cb77bce1a0bdaedc29445d)

Use a dedicated RTX 5080 CUDA worker for a new clock. Use Python 3.11+ with PyTorch, Transformers, pandas, sentencepiece, tokenizers and protobuf. Keep assertions enabled and use a Windows System event log readable by the process when available. Exact measured versions and device properties are recorded in environment.json. Run the following in a private directory from which raw upstream data may be read. Each destination must be new or empty.

```sh
python source/stage.py --lever-zip /downloads/lever.zip --spider-zip /downloads/spider_data.zip --model-dir /downloads/model --work staged
python source/measure.py --work staged --output fresh
python -c "import json,sys; from pathlib import Path; from review import analyze; print(json.dumps(analyze(Path(sys.argv[1])), indent=2))" fresh
```

The measured cache construction makes failed, censored, volatile and unordered-LIMIT queries opaque to cross-literal substitution. The two-second SQLite capture deadline can yield different outcomes on another machine. The source runner compares captured class fingerprints against historical observations and checks each newly paid score against its same-worker exhaustive reference. Database names and public source indices support independent joins. The observations contain no original SQL, prompts, token sequences or database rows.

Two arm repeats per question permit a within-arm noise check. The published estimates describe elapsed time for a resident singleton model on the measured backend, with this complete execution cache and pretokenization convention. Changed acceleration settings, hardware, batching, or preparation costs define different services.

An optional second implementation in R with jsonlite independently reconstructs every exhaustive binary32 ranking, checks observed deliveries and score coordinates, and verifies all three paired mean contrasts.

```sh
Rscript --vanilla independent.R recorded
```

The [timing and fidelity receipt](RESULTS.md) includes the two original-success/fresh-error slot hashes on public row 696, the resulting service outcomes and agreement with all 100 historical exhaustive winners. The offline replay checks both the original and fresh result classes. Results are available per question and database in recorded/report.json.
