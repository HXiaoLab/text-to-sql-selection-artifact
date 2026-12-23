"""Rebuild the original 14B ChatML without executing SQL or reading judgments."""

import argparse
import gzip
import json
from functools import lru_cache
from itertools import islice
from pathlib import Path

import numpy as np
from pack_qwen import EX, FILES, A, B, assignments, digest, sha, store
from tokenizers import Tokenizer


def main(package, source, prompts, tokenizer, output):
    archive = package / "data" / "selection" / "bird.jsonl.gz"
    for key, p in (("archive", archive), ("dev", prompts), ("tokenizer", tokenizer)):
        assert digest(p) == FILES[key]
    import prepare

    prepare.stage_bird(source)
    dev = json.loads((source / "dev.json").read_bytes())
    phases = assignments(archive)
    prepare.check(source / "preds.json", prepare.PINS["preds"])
    predictions = json.loads((source / "preds.json").read_bytes())
    hashes = [[sha(t) for t in dict.fromkeys(r["pred_sqls"])] for r in predictions]
    with gzip.open(archive, "rt") as f:
        expected = {
            r["qid"]: (r["db"], hashes[r["qid"]])
            for r in map(json.loads, f)
            if r["panel"] == "OmniSQL"
        }
    assert len(dev) == len(expected) == 1534

    @lru_cache
    def schema(db):
        return prepare.schema(source / "db" / (db + ".sqlite"))

    def prompt(item):
        assert set(item) == {"text", "qid", "i", "j"}
        q, i, j = item["qid"], item["i"], item["j"]
        src = dev[q]
        db, hashes = expected[q]
        assert db == src["db_id"] and src["question_id"] == q
        left, right = item["text"].split(A)[1].split(B)
        left, right = left.split(EX)[0], right.split(EX)[0]
        assert sha(left) == hashes[i] and sha(right) == hashes[j]
        attrs = dict(
            database=db,
            schema=schema(db),
            question=src["question"],
            evidence=src["evidence"],
            candidate_A=left,
            candidate_B=right,
        )
        return (
            prepare.SYSTEM + prepare.USER + prepare.packed(attrs, False).decode() + prepare.SUFFIX
        )

    tok = Tokenizer.from_file(str(tokenizer))
    tok.no_padding()
    tok.no_truncation()
    ids = bytearray()
    rows = []
    with prompts.open() as f:
        while group := list(islice(f, 128)):
            items = [json.loads(line) for line in group]
            encoded = tok.encode_batch([prompt(t) for t in items], add_special_tokens=False)
            for r, encoding in zip(items, encoded, strict=True):
                key = r["qid"], r["i"], r["j"]
                seq = encoding.ids
                assert seq.count(151644) == 3 and seq.count(151645) == 2 and 151643 not in seq
                assert len(seq) < 8192
                rows.append((*key, phases.pop(key), len(ids) // 4, len(seq)))
                ids.extend(np.asarray(seq, dtype="<i4").tobytes())
    assert not phases and len(rows) == 42014
    print(json.dumps(store(rows, ids, output), indent=2, sort_keys=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("package", "source", "prompts", "tokenizer", "output"):
        p.add_argument(arg, type=Path)
    main(**vars(p.parse_args()))
