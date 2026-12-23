"""Pack private prompts as token IDs for one blinded classifier run."""

import argparse
import gzip
import json
from collections import defaultdict
from hashlib import file_digest, sha256
from itertools import islice, permutations
from pathlib import Path

import numpy as np
from tokenizers import Tokenizer


def digest(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def assignments(archive):
    sets = defaultdict(list)
    all_pairs = set()
    with gzip.open(archive, "rt", encoding="utf-8") as f:
        for obj in map(json.loads, f):
            if obj["panel"] != "OmniSQL":
                continue
            q = obj["qid"]
            valid = [i for i, b in enumerate(obj["groups"]) if b is not None]
            if len({obj["groups"][i] for i in valid}) > 1:
                sets[obj["db"]].append(q)
            all_pairs.update((q, i, j) for i, j in permutations(valid, 2))
    many = set().union(*sets.values())
    pilot = {
        q
        for ids in sets.values()
        for q in sorted(ids, key=lambda q: sha256(f"picker9-v1|{q}".encode()).digest())[:3]
    }
    assert len(sets) == 11 and len(pilot) == 33 and len(many) == 729 and len(all_pairs) == 42014
    return {key: 0 if key[0] in pilot else (1 if key[0] in many else 2) for key in all_pairs}


def pack(data, tokenizer, archive, output):
    info = json.loads(Path(__file__).with_name("models.json").read_text())["g9"]
    assert digest(tokenizer) == info["files"]["tokenizer.json"]["sha256"]
    tok = Tokenizer.from_file(str(tokenizer))
    tok.no_truncation()
    tok.no_padding()
    assert (
        tok.token_to_id("<pad>") == 0
        and tok.token_to_id("<bos>") == 2
        and tok.token_to_id("<eos>") == 1
    )
    phases = assignments(archive)
    index = []
    content = bytearray()
    with data.open("rb") as source:
        while lines := list(islice(source, 128)):
            rows = list(map(json.loads, lines))
            for row, enc in zip(rows, tok.encode_batch([x["text"] for x in rows]), strict=True):
                assert set(row) == {"qid", "i", "j", "text"}
                key = row["qid"], row["i"], row["j"]
                phase = phases.pop(key)
                ids = enc.ids
                assert ids[0] == 2 and ids.count(2) == 1 and 0 not in ids and 1 not in ids
                assert 2 < len(ids) <= 8192
                index.append((*key, phase, len(content) // 4, len(ids)))
                content.extend(np.asarray(ids, dtype="<i4").tobytes())
    assert not phases
    idx = np.array(index, dtype="<i4")
    assert np.bincount(idx[:, 3]).tolist() == [990, 25160, 15864]
    with output.open("xb") as out:
        np.savez_compressed(out, idx=idx, ids=np.frombuffer(content, dtype="<i4"))
    print(
        json.dumps(
            {
                "pairs": len(index),
                "prompt_sha256": digest(data),
                "token_sha256": sha256(content).hexdigest(),
                "idx_sha256": sha256(idx.tobytes()).hexdigest(),
                "file_sha256": digest(output),
                "tokens": len(content) // 4,
                "by_phase": [
                    [
                        int(len(l)),
                        int(l.sum()),
                        int(l.min()),
                        int(np.median(l)),
                        int(np.percentile(l, 95)),
                        int(l.max()),
                    ]
                    for l in [idx[idx[:, 3] == i, 5] for i in (0, 1, 2)]
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Require validation checks")
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("data", "tokenizer", "archive", "output"):
        p.add_argument(n, type=Path)
    pack(**vars(p.parse_args()))
