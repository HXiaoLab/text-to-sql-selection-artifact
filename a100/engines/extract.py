"""Regenerate the numerical native ledgers from the original authorized A100 return."""
import argparse
import gzip
import hashlib
import json
import zipfile
from pathlib import Path


def outcome(row):
    return tuple(row.get(field) for field in ("status", "arity", "rows", "ordered"))


def first_ids(values):
    index = {}
    return [index.setdefault(v, i) for i, v in enumerate(values)]


def extract(source):
    sha = lambda data: hashlib.sha256(data).hexdigest()
    with zipfile.ZipFile(source) as z:
        receipt = json.loads(z.read("native/stage-receipt.json"))["hashes"]

        def get(name):
            data = z.read("native/" + name)
            if sha(data) != receipt[name]:
                raise ValueError("Native input checksum mismatch")
            return json.loads(gzip.decompress(data))

        panels = {"bird": [], "spider": []}
        for name in sorted(receipt):
            if not name.endswith("/oracle.json.gz"):
                continue
            suite, db, _ = name.split("/")
            blocks = {engine: [get(f"{suite}/{db}/{engine}-{rep}.json.gz")
                               for rep in (0, 1)] for engine in ("pg", "duck")}
            for q in get(name):
                slots = q["slots"]
                literals = [s["literal"] for s in slots]
                tokens = [s["token"] for s in slots]
                record = dict(id=q["id"], db=db, texts=first_ids(literals),
                              keys=first_ids(tokens), priors=[s["prior"] for s in slots],
                              logp=[s["logp"] for s in slots], winner=q["winner"])
                for engine, passes in blocks.items():
                    record[engine] = []
                    result_ids = {}
                    for rep, block in enumerate(passes):
                        assert (block["suite"], block["engine"], block["rep"]) == (suite, engine, rep)
                        refs = block["references"][str(q["id"])]
                        labels = [result_ids.setdefault(outcome(refs[t]), len(result_ids))
                                  if refs[t]["status"] == "ok" else None for t in literals]
                        services = {}
                        for r in block["services"]:
                            if r["id"] != q["id"]:
                                continue
                            assert r["db"] == db and r["oracle_winner"] == q["winner"]
                            assert r["literal"] == literals[r["slot"]] and r["ns"] == r["end_ns"] - r["start_ns"]
                            reads = []
                            for x in r["reads"]:
                                assert x["literal"] == literals[x["slot"]]
                                reads.append([x["slot"], x["executed"], x["ns"], x["sql_fetch_ns"],
                                              x["hash_ns"], int(outcome(x) == outcome(refs[x["literal"]]))])
                            scores = [[tokens.index(x["token"]), x["logp"], x["ns"], x["forward_ns"]]
                                      for x in r["scores"]]
                            arm = "Zero" if r["arm"] == "R" else r["arm"]
                            assert arm not in services
                            services[arm] = dict(slot=r["slot"], exact=r["exact"], same_result=r["same_result"],
                                                 ns=r["ns"], reads=reads, scores=scores)
                        record[engine].append(dict(labels=labels, services=services))
                panels[suite].append(record)
        return panels


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Enable Python assertions")
    data = json.dumps(extract(args.archive), separators=(",", ":"), allow_nan=False).encode()
    with args.output.open("xb") as f, gzip.GzipFile("", mode="wb", fileobj=f, mtime=0) as gz:
        gz.write(data)
