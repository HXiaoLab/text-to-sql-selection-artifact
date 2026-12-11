"""Prepare the public numerical projection from the original runner exports.

For maintainers with the private recorder inputs only. Reviewers use replay.py.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def keep(row, fields):
    return {k: row[k] for k in fields.split()}


def classes(values):
    seen = {}
    return [seen.setdefault(x, len(seen)) for x in values]


def dump(directory, name, rows):
    data = b"".join(json.dumps(row, separators=(",", ":"), allow_nan=False).encode() + b"\n"
                    for row in rows)
    (directory / (name + ".jsonl.gz")).write_bytes(gzip.compress(data, mtime=0))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archives", type=Path)
    p.add_argument("controls", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    dest = args.output
    dest.mkdir(exist_ok=True, parents=True)
    files = [args.archives / name for name in ("full-results.zip", "local-retry-keepalive-results.zip")]
    raw, live = map(ZipFile, files)
    source = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    for stage in ("lever-full", "flash", "grade", "prepaid", "batch", "cache", "load", "generation-vllm"):
        archive = live if stage == "generation-vllm" else raw
        hashes = json.loads(archive.read(stage + "/stage-receipt.json"))["hashes"]
        for file, digest in hashes.items():
            assert hashlib.sha256(archive.read(f"{stage}/{file}")).hexdigest() == digest

    def rows(file):
        z = live if file.startswith("generation-vllm/") else raw
        return [json.loads(line) for line in z.read(file + ".jsonl").splitlines()]

    def questions(prefix):
        return [json.loads(raw.read(f)) for f in sorted(raw.namelist()) if f.startswith(prefix)]

    metadata = args.controls / "grade-reference.json.gz"
    source[metadata.name] = hashlib.sha256(metadata.read_bytes()).hexdigest()
    (dest / "source-sha256.json").write_text(json.dumps(source, indent=2) + "\n")
    grade = {q["q"]: q for q in json.loads(gzip.decompress(metadata.read_bytes()))}
    controls = []
    for x in questions("grade/grade-q"):
        q = grade[x["q"]]
        c = x["first_token_control"]
        assert c["keys"] == [v["key"] for v in x["scores"]]
        assert [v["hash"] for v in x["scores"]] == [v["hash"] for v in q["verifications"]]
        controls.append(dict(q=x["q"], role=x["role"],
            slots=[keep(s, "text key tier result") for s in q["slots"]],
            eligible=[e["conservative"] for e in q["executions"]],
            keys=c["keys"], native=[v["score"] for v in x["scores"]],
            archived=[v["old_score"] for v in x["scores"]],
            singleton=c["singleton"]["logits"], mixed=c["mixed"]["logits"]))
    dump(dest, "gradesql", controls)
    dump(dest, "flash", [dict(q=x["q"], groups=[keep(g, "slot votes") for g in x["groups"]],
        singleton=[r["logits"][0] for r in x["single_raw"]], mixed=x["mixed_raw"]["logits"],
        archived_slot=x["historical"]["slot"]) for x in questions("flash/flash-q")])
    dump(dest, "lever", [dict(q=x["q"], native=x["values"]["native"]["logp"],
        singleton=x["values"]["singleton"]["logp"]) for x in questions("lever-full/q")])

    refs = rows("batch/reference")
    assert refs == rows("load/reference")
    base = {x["id"]: x for x in refs if x["B"] == 1}
    assert all(base[x["id"]] == x for x in rows("cache/reference"))
    dbs = sorted(set(x["db"] for x in refs))
    lookup = {q: dbs.index(v["db"]) for q, v in base.items()}
    saved = []
    for x in refs:
        if x["B"] != 1:
            continue
        q = x["id"]
        others = [y for y in refs if y["id"] == q]
        for y in others:
            assert all(y[k] == x[k] for k in ("tokens", "priors", "order", "literals", "labels"))
        saved.append(dict(id=q, cluster=lookup[q], order=x["order"], priors=x["priors"],
                          tokens=classes(x["tokens"]), labels=classes(x["labels"]),
                          literals=classes(x["literals"]),
                          scores={str(y["B"]): y["scores"] for y in others}))
    dump(dest, "references", saved)
    prepaid = {v["id"]: v for v in rows("prepaid/reference")}
    for q, x in prepaid.items():
        assert all(x[k] == base[q][k] for k in ("priors", "tokens", "literals", "scores"))
        assert classes(x["labels"]) == classes(base[q]["labels"])
    prepared = []
    for x in rows("prepaid/services"):
        r = prepaid[x["id"]]
        assert x["scores"] == [r["scores"][i] for i in x["inputs"]]
        assert x["literal"] == r["literals"][x["selected"]]
        prepared.append(keep(x, "id rep arm selected paid inputs elapsed_ns literal"))
    dump(dest, "prepaid", prepared)
    batch = []
    scores = {(x["id"], x["B"]): x["scores"] for x in refs}
    for x in rows("batch/services"):
        for b in x["batches"]:
            assert b["scores"] == [scores[x["id"], x["B"]][i] for i in b["inputs"]]
        batch.append(dict(keep(x, "id rep arm B slot elapsed_ns exec_ns forward_ns paid earliest_sequential overshoot"),
                          inputs=[i for b in x["batches"] for i in b["inputs"]], reads=len(x["sql"])))
    dump(dest, "batch", batch)
    dump(dest, "saturation", [keep(x, "rep B n elapsed_ns pad_tokens") for x in rows("batch/saturation")])

    builds = [dict(keep(x, "state rep ms entries"), by_question=[keep(r, "id ms") for r in x["rows"]])
              for x in rows("cache/builds")]
    dump(dest, "builds", builds)
    cache = []
    for x in rows("cache/services"):
        row = keep(x, "id rep state arm")
        assert x["memo"]["memo"] and x["memo"]["literal"] == x["initial"]["literal"]
        row["memo_ms"] = x["memo"]["ms"]
        for field in ("initial", "revisit"):
            v = x[field]
            r = base[x["id"]]
            assert v["literal"] == r["literals"][v["slot"]]
            assert all(f["logp"] == r["scores"][f["slot"]] for f in v["forwards"])
            row[field] = dict(keep(v, "slot ms"), reads=sum(c["executed"] for c in v["captures"]),
                              captures=len(v["captures"]), paid=len(v["forwards"]))
        cache.append(row)
    dump(dest, "cache", cache)

    live_rows = []
    for x in rows("generation-vllm/services"):
        if x["N"] != 5:
            continue
        services = [dict(keep(s, "arm B select_ns exec_ns"), forward_ns=sum(b["forward_ns"] for b in s["batches"]))
                    for s in x["services"]]
        live_rows.append(dict(keep(x, "id N fresh_draws gen_ns preview_ns inline_arm inline_width inline_total_ns"),
                              services=services))
    dump(dest, "generation", live_rows)
    blocks = []
    for x in rows("load/open_loop"):
        blocks.append(dict(keep(x, "B rep arm offered_fraction offered_qps makespan_ns"),
                           rows=[keep(v, "id slot end_to_end_ns paid") for v in x["rows"]]))
    dump(dest, "open-loop", blocks)


if __name__ == "__main__":
    main()
