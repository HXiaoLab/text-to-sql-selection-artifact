"""Stream a frozen question and both prompt orders at a time. No gold or model scores."""
from functools import cache
import gzip
from itertools import combinations
import json
from pathlib import Path

from panel import PANEL, USER, SUFFIX, Question, compact, digest, load_panel

FILE = Path(__file__).with_name("expanded.json.gz")
CONTENT = "b1348c16d32a83c8fffded7664bb68a17adc1da21e1ee78b4bd8f22ad5867afd"
COUNTS = {
    # lists, SQL, pairs, pairs restricted to first five draws, prior lists
    "dpc": (500, 2251, 4138, 4138, 132),
    "ops": (1534, 8458, 22568, 9436, 0),
}


@cache
def _inputs():
    raw = gzip.decompress(FILE.read_bytes())
    if digest(raw) != CONTENT:
        raise ValueError("Expanded input checksum mismatch")
    datasets = json.loads(raw)
    prev = json.loads(gzip.decompress(PANEL.read_bytes()))
    return datasets, prev["system"], prev["schemas"]


def _pairs(name, qid, texts, question, evidence, db, system, schema):
    def prompt(a, b):
        msg = dict(database=db, schema=schema, question=question, evidence=evidence,
                   candidate_A=texts[a], candidate_B=texts[b])
        return system + USER + compact(msg) + SUFFIX

    # Original DPC hash, separate panel namespace for OmniSQL. Ordered pairs are stable
    # across 5- and 8-draw prefixes even when the source draws contain repeats.
    seed = "bird-pairwise-v1" if name == "dpc" else "bird-pairwise-ops-v1"
    hashes = [digest(t.encode()) for t in texts]
    for i, j in combinations(range(len(texts)), 2):
        pid = digest(compact([seed, db, qid, hashes[i], hashes[j]]).encode())
        a, b = (i, j) if int(pid[:2], 16) % 2 == 0 else (j, i)
        canonical, reverse = prompt(a, b), prompt(b, a)
        yield dict(id=pid, i=i, j=j, a=a, b=b, qid=qid, db=db, prompt=canonical,
                   reverse=reverse, prompt_sha256=digest(canonical.encode()),
                   reverse_sha256=digest(reverse.encode()))


def iter_panel(name):
    """Yield distinct candidates and complete results on Full Dev in source order per list.
    The first 5 draws are represented by candidate indices < q.first5. Filter pairs by
    p['j'] < q.first5, never take the first choose(q.first5, 2) pairs of an 8-draw list.
    """
    if name not in COUNTS:
        raise ValueError("Expected dpc or ops")
    datasets, system, schemas = _inputs()
    for r in datasets[name]:
        texts, db, qid = list(r["texts"]), r["db"], r["id"]
        pairs = list(_pairs(name, qid, texts, r["question"], r["evidence"], db, system, schemas[db]))
        q = Question(qid, db, texts, list(r["labels"]), pairs)
        q.old = r["old"]
        q.draws = list(r["draws"])
        q.first5 = len(set(q.draws[:5]))
        q.first_positions = [q.draws.index(i) for i in range(len(texts))]
        q.success = [s == "ok" for s in r["status"]]
        q.all_success = all(q.success)
        if name == "dpc":
            q.mini_labels = list(r["mini_labels"])
            q.mini_success = [s == "ok" for s in r["mini_status"]]
        yield q


def validate():
    """CPU integrity check, including all 1,129 original pairs in both orders."""
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    old = {q.qid: q for q in load_panel()}
    seen = set()
    for name, expected in COUNTS.items():
        dbs, ids, previous = set(), set(), set()
        n = pairs = prefix = 0
        for q in iter_panel(name):
            assert q.qid not in ids and type(q.qid) is int
            dbs.add(q.db)
            ids.add(q.qid)
            m = len(q.texts)
            assert 1 <= m == len(set(q.texts)) == len(q.labels) == len(q.success) <= len(q.draws)
            assert len(q.draws) == (5 if name == "dpc" else 8)
            assert list(dict.fromkeys(q.draws)) == list(range(m))
            assert q.first5 == sum(i < 5 for i in q.first_positions)
            checks = [(q.labels, q.success)]
            if name == "dpc":
                checks.append((q.mini_labels, q.mini_success))
            for labels, success in checks:
                assert len(labels) == len(success) == m
                for i, label in enumerate(labels):
                    assert label == labels.index(label)
                    assert success[i] or (label == i and labels.count(i) == 1)
            if q.old:
                ref = old[q.qid]
                assert q == ref and q.pairs == ref.pairs
                previous.add(q.qid)
            assert len(q.pairs) == m * (m - 1) // 2
            for p in q.pairs:
                assert p["id"] not in seen
                seen.add(p["id"])
                assert (p["i"], p["j"]) == tuple(sorted([p["a"], p["b"]]))
                assert p["i"] < p["j"] < m
            n += m
            pairs += len(q.pairs)
            prefix += sum(p["j"] < q.first5 for p in q.pairs)
        assert len(dbs) == 11
        assert previous == (set(old) if name == "dpc" else set())
        assert (len(ids), n, pairs, prefix, len(previous)) == expected
    return COUNTS.copy()


if __name__ == "__main__":
    print(validate())
