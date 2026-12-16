"""Optional check of three syntax counts on private, hash-matched BIRD candidates.

Only read SQL text. No SQLite connections, prompts, training, or model calls.
The ordinary replay uses the public counts and does not import SQLGlot.
"""

import argparse
import gzip
import json
import logging
from hashlib import sha256
from pathlib import Path

import sqlglot
from sqlglot import exp

ROOT = Path(__file__).resolve().parents[1]
PIN = "30.37.0"
EXPANDED = "b1348c16d32a83c8fffded7664bb68a17adc1da21e1ee78b4bd8f22ad5867afd"


def counts(text):
    try:
        parts = [
            p
            for p in sqlglot.parse(text, read="sqlite", error_level=sqlglot.ErrorLevel.RAISE)
            if p is not None
        ]
    except sqlglot.errors.SqlglotError:
        return None
    if len(parts) != 1 or not isinstance(parts[0], exp.Query):
        return None
    return [sum(1 for _ in parts[0].find_all(t)) for t in (exp.Join, exp.Distinct, exp.Group)]


def compute(rows, expanded, source):
    if expanded:
        data = gzip.decompress(expanded.read_bytes())
        if sha256(data).hexdigest() != EXPANDED:
            raise ValueError("Unrecognized candidate file")
        texts = {(p, q["id"]): q["texts"] for p, panel in json.loads(data).items() for q in panel}
    else:
        dpc = json.loads((source / "candidates.json").read_bytes())
        omni = json.loads((source / "preds.json").read_bytes())
        texts = {}
        for z in rows:
            name, i = z["panel"], z["qid"]
            draws = dpc[str(i)] if name == "dpc" else omni[i]["pred_sqls"]
            distinct = list(dict.fromkeys(draws))
            assert [distinct.index(t) for t in draws] == z["draws"]
            texts[name, i] = distinct
    out = []
    for z in rows:
        name, i = z["panel"], z["qid"]
        sql = texts.pop((name, i))
        assert [sha256(t.encode()).hexdigest() for t in sql] == z["hashes"]
        values = [counts(t) if ok else None for t, ok in zip(sql, z["success"], strict=True)]
        out.append(dict(panel=name, qid=i, counts=values))
    assert not texts and len(out) == 2034
    return out


def main():
    if not __debug__ or sqlglot.__version__ != PIN:
        raise RuntimeError(f"Use SQLGlot {PIN} with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    paths = parser.add_mutually_exclusive_group(required=True)
    paths.add_argument("--expanded", type=Path)
    paths.add_argument("--source", type=Path)
    parser.add_argument(
        "--export", type=Path, help="Author build only. Requires a new destination."
    )
    args = parser.parse_args()
    logging.getLogger("sqlglot").disabled = True
    with gzip.open(ROOT / "data/lists.jsonl.gz", "rt", encoding="utf-8") as f:
        rows = list(map(json.loads, f))
    values = compute(rows, args.expanded, args.source)
    data = b"".join((json.dumps(r, separators=(",", ":")) + "\n").encode() for r in values)
    if args.export:
        with args.export.open("xb") as f:
            with gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=6) as g:
                g.write(data)
    else:
        assert data == gzip.decompress((ROOT / "data/operators.jsonl.gz").read_bytes())
    print("Verified SQL hashes and operator counts.", sha256(data).hexdigest(), flush=True)
    for panel in ("dpc", "ops"):
        n = sum(sum(z["success"]) for z in rows if z["panel"] == panel)
        parsed = sum(v is not None for r in values if r["panel"] == panel for v in r["counts"])
        print(panel, "eligible executions", n, "parsed", parsed)


if __name__ == "__main__":
    main()
