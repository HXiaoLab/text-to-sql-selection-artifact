"""Common file operations and input structure checks for the offline replay."""

import csv
import gzip
import json
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def stream(dataset):
    with gzip.open(ROOT / "data" / (dataset + ".jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def outfile(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def writecsv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for row in rows for k in row)), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def lists():
    panels = {"dpc": {}, "ops": {}}
    for row in stream("lists"):
        q = SimpleNamespace(**row)
        cohort = panels[q.panel]
        assert q.qid not in cohort
        q.texts, q.labels = q.hashes, q.groups
        n = len(q.texts)
        assert list(dict.fromkeys(q.draws)) == list(range(n))
        assert len(q.draws) == (5 if q.panel == "dpc" else 8)
        q.first5 = len(set(q.draws[:5]))
        assert len(q.ex) == len(q.labels) == len(q.success) == len(set(q.hashes)) == n
        assert all(v is None if q.qid == 701 else v in (0, 1) for v in q.ex)
        assert all(
            q.labels.index(g) == g and (q.success[i] and q.success[g] or q.labels.count(g) == 1)
            for i, g in enumerate(q.labels)
        )
        seed = "bird-pairwise-v1" if q.panel == "dpc" else "bird-pairwise-ops-v1"
        q.pairs = []
        for (i, j), first in zip(combinations(range(n), 2), q.first_A, strict=True):
            raw = json.dumps(
                [seed, q.db, q.qid, q.hashes[i], q.hashes[j]], separators=(",", ":")
            ).encode()
            a, b = (i, j) if sha256(raw).digest()[0] % 2 == 0 else (j, i)
            assert a == first
            q.pairs.append(dict(i=i, j=j, a=a, b=b))
        cohort[q.qid] = q
    assert len(panels["dpc"]) == 500 and len(panels["ops"]) == 1534
    assert panels["dpc"].keys() <= panels["ops"].keys()
    assert sum(q.changed_question for q in panels["ops"].values()) == 4
    assert sum(q.old for q in panels["dpc"].values()) == 132
    assert len({q.db for q in panels["dpc"].values()}) == 11
    assert len({q.db for q in panels["ops"].values()}) == 11
    return panels


def wins(q, model):
    observed = q.judgments[model]
    assert len(observed) == 2 * len(q.pairs) and set(observed) <= set("AB")
    return [
        [p["a" if (x == "A") != rev else "b"] for rev, x in enumerate(observed[2 * k : 2 * k + 2])]
        for k, p in enumerate(q.pairs)
    ]
