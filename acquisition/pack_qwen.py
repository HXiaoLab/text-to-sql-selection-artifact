"""Private token packs for paired Qwen inference and training. No prompt text is exported."""

import argparse
import csv
import gzip
import json
import unicodedata
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from itertools import islice
from pathlib import Path

import numpy as np
from tokenizers import Tokenizer

HERE = Path(__file__).resolve().parent

from pack import assignments

FILES = {
    "dev": "8f1ececd2c886a0e0b30f9b0fa17f2f51b846cc0100b0989ac36b549afc9a360",
    "archive": "d8de81133c42dd54642132ba3b10f72b57fc37f2eaff0f18508c1c9bbb2ca228",
    "tokenizer": "c0382117ea329cdf097041132f6d735924b697924d6f6fc3945713e96ce87539",
    "picker": "e19905473def237f630b9b45301e949e7d494bb05b815b1c6bab560bd91590c7",
    "bird": "2ee64aa593e1adc59be7d5b9ce2395372a8ee27fdd94a3fb4d2fe09f3cd34bc8",
}
HEAD = "<|im_start|>system\nYou are Qwen, created by Alibaba Cloud. You are a helpful assistant.<|im_end|>\n<|im_start|>user\n"
TAIL = "<|im_end|>\n<|im_start|>assistant\n"
A = "\n\n**************************\nCandidate A\n"
B = A.replace("Candidate A", "Candidate B")
END = '\n\nJust output the correct answer "A" or "B".\n'
EX = "\nExecution result\n"


def digest(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def sha(text):
    return sha256(text.encode()).hexdigest()


def norm(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def normsql(text):
    return norm(text).rstrip(";").strip()


def statement(text):
    return norm(text.split("\nQuestion: ", 1)[1].split("\nHint:", 1)[0])


def encode(tok, samples):
    return tok.encode_batch([HEAD + t + TAIL for t in samples], add_special_tokens=False)


def store(rows, ids, path):
    idx = np.asarray(rows, dtype="<i4")
    tokens = np.frombuffer(ids, dtype="<i4")
    assert idx.ndim == 2 and np.array_equal(np.cumsum(idx[:, -1]) - idx[:, -1], idx[:, -2])
    assert len(tokens) == idx[:, -1].sum()
    with path.open("xb") as f:
        np.savez_compressed(f, idx=idx, ids=tokens)
    return dict(
        records=len(idx),
        tokens=len(tokens),
        max_length=int(idx[:, -1].max()),
        token_sha256=sha256(tokens.tobytes()).hexdigest(),
        index_sha256=sha256(idx.tobytes()).hexdigest(),
        file_sha256=digest(path),
    )


def dev_pack(opts, tok):
    phases = assignments(opts.archive)
    rows = []
    ids = bytearray()
    seen = set()
    with opts.dev.open() as f:
        while batch := list(islice(f, 256)):
            items = [json.loads(x) for x in batch]
            for row, enc in zip(items, encode(tok, [x["text"] for x in items]), strict=True):
                assert set(row) == {"qid", "i", "j", "text"}
                key = row["qid"], row["i"], row["j"]
                seen.add(statement(row["text"]))
                seq = enc.ids
                assert (
                    seq.count(151644) == 3
                    and seq.count(151645) == 2
                    and 151643 not in seq
                    and len(seq) <= 8192
                )
                rows.append((*key, phases.pop(key), len(ids) // 4, len(seq)))
                ids.extend(np.asarray(seq, dtype="<i4").tobytes())
    assert not phases and len(rows) == 42014
    info = store(rows, ids, opts.out / "qwen.npz")
    info["phase_counts"] = np.bincount(np.asarray(rows)[:, 3]).tolist()
    assert info["phase_counts"] == [990, 25160, 15864]
    return seen, info


def training(opts, tok, dev_texts):
    with gzip.open(opts.archive, "rt") as f:
        dev_dbs = {r["db"] for r in map(json.loads, f) if r["panel"] == "OmniSQL"}
    official = defaultdict(set)
    with opts.bird.open() as f:
        for r in map(json.loads, f):
            official[(r["db_id"], norm(r["question"]))].add(normsql(r["SQL"]))
    candidates = defaultdict(dict)
    bad = set()
    vote = {}
    counts = Counter()
    dbs = set()
    items = set()
    alignment = Counter()
    with opts.picker.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            counts["raw"] += 1
            db = r["question_id"].split("_", 1)[1]
            dbs.add(db)
            t = r["text"]
            q = statement(t)
            k = (db, q)
            items.add(k)
            assert int(r["label"]) in (0, 1) and t.endswith(END) and t.count(A) == t.count(B) == 1
            if db in dev_dbs or q in dev_texts:
                counts["dev_overlap"] += 1
                continue
            if db == "european_football_1":
                counts["related_football_database"] += 1
                continue
            if len(official.get(k, ())) != 1:
                counts["no_unique_filtered_reference"] += 1
                continue
            prefix, rest = t[: -len(END)].split(A)
            both = rest.split(B)
            chosen, other = both[:: 1 if r["label"] == "0" else -1]
            winners = chosen.split(EX)
            losers = other.split(EX)
            assert len(winners) == len(losers) == 2
            good, bad_sql = normsql(winners[0]), normsql(losers[0])
            gold = next(iter(official[k]))
            alignment[str(int(good == gold)) + str(int(bad_sql == gold))] += 1
            if bad_sql == gold or good == bad_sql or winners[1].strip() == losers[1].strip():
                counts["conflict_or_equal_preview"] += 1
                continue
            if not winners[1].startswith("Rows:") or not losers[1].startswith("Rows:"):
                counts["missing_execution"] += 1
                continue
            for s, label in [(good, 1), (bad_sql, 0)]:
                if vote.setdefault((k, s), label) != label:
                    bad.add(k)
            key = (good, bad_sql)
            current = candidates[k].get(key)
            if current:
                counts["duplicate_pair"] += 1
            triple = (prefix, chosen, other)
            if current is None or triple < current:
                candidates[k][key] = triple
    assert counts["raw"] == 15152 and not dbs.intersection(dev_dbs)
    assert alignment["10"] > 100 and alignment["10"] > 10 * alignment["01"]
    usable_dbs = sorted(
        {k[0] for k in candidates if k not in bad}, key=lambda d: sha("sqlj19-validation|" + d)
    )
    held = set(usable_dbs[:5])
    between = {q for d, q in candidates if d in held} & {q for d, q in candidates if d not in held}
    ids = bytearray()
    rows = []
    details = defaultdict(list)
    pairs = []
    for k, choices in sorted(candidates.items()):
        db, q = k
        if k in bad or q in between:
            counts["ambiguous_question"] += len(choices)
            continue
        ranked = sorted(
            choices, key=lambda x: sha(json.dumps(["sqlj19-pair", *k, *x], ensure_ascii=False))
        )
        counts["above_four_per_question"] += max(0, len(ranked) - 4)
        for key in ranked[:4]:
            prefix, c, d = choices[key]
            ab, ba = encode(tok, [prefix + A + c + B + d + END, prefix + A + d + B + c + END])
            if max(len(ab.ids), len(ba.ids)) > 2048:
                counts["over_2048"] += 1
                continue
            group = int(db in held)
            pair_id = len(pairs)
            pairs.append(k)
            details[group].append(k)
            for label, enc in enumerate([ab, ba]):
                seq = enc.ids
                assert seq.count(151644) == 3 and seq.count(151645) == 2 and 151643 not in seq
                rows.append((pair_id, group, label, len(ids) // 4, len(seq)))
                ids.extend(np.asarray(seq, dtype="<i4").tobytes())
    assert len(pairs) + sum(v for k, v in counts.items() if k != "raw") == counts["raw"]
    assert {d for d, q in details[0]}.isdisjoint({d for d, q in details[1]})
    assert {q for d, q in details[0]}.isdisjoint({q for d, q in details[1]})
    assert not dev_texts.intersection(q for d, q in pairs)
    info = store(rows, ids, opts.out / "fit.npz")
    info.update(
        filters=dict(counts),
        raw_normalized_db_question_keys=len(items),
        source_databases=len(dbs),
        exact_reference_alignment=dict(alignment),
        held_out_databases=sorted(held),
    )
    for i, name in enumerate(["train", "validation"]):
        info[name] = dict(
            databases=len(set(d for d, q in details[i])),
            questions=len(set(details[i])),
            unordered_pairs=len(details[i]),
            presentations=2 * len(details[i]),
            tokens=sum(r[-1] for r in rows if r[1] == i),
        )
    return info


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in [*FILES, "out"]:
        p.add_argument(name, type=Path)
    opts = p.parse_args()
    for field, expected in FILES.items():
        assert digest(getattr(opts, field)) == expected, field
    tok = Tokenizer.from_file(str(opts.tokenizer))
    tok.no_truncation()
    tok.no_padding()
    assert [tok.encode(x, add_special_tokens=False).ids for x in ("A", "B")] == [[32], [33]]
    opts.out.mkdir(parents=True, exist_ok=True)
    seen, dev = dev_pack(opts, tok)
    fit = training(opts, tok, seen)
    result = json.dumps(dict(inputs=FILES, dev=dev, fit=fit), indent=2, sort_keys=True) + "\n"
    (opts.out / "packs.json").write_text(result)
    print(result)
