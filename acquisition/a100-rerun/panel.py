"""Read the compact private transfer panel and reconstruct exact registered ChatML."""
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from pathlib import Path
import gzip
import hashlib
import json

HERE = Path(__file__).resolve().parent
PANEL = HERE / "panel.json.gz"
SOURCE_PROMPTS = "5c15c0502985a3b188916222d074788db9460f3bc5ea66b6f294234dc5ebe22a"
ROSTER = "7ec6d18e2b32b060c61bcaaeb1534f514c7b25f47d0241b80bddc0cee3a9d25a"
DRAWS = "b45fd3525346437c8a8fef4cb094c607ec85b6b93d26f9631c09f4b3a4e29f7c"
USER = "<|im_end|>\n<|im_start|>user\n"
SUFFIX = "<|im_end|>\n<|im_start|>assistant\n"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


@dataclass
class Question:
    qid: int
    db: str
    texts: list
    labels: list
    pairs: list


def load_panel():
    pack = json.loads(gzip.decompress(PANEL.read_bytes()))
    questions = []
    recovered = []
    for q in pack["questions"]:
        texts = q["texts"]
        assert len(set(texts)) == len(texts) == len(q["labels"])
        assert [tuple(p[:2]) for p in q["pairs"]] == list(combinations(range(len(texts)), 2))
        pairs = []
        for i, j, a, b, pid, stamp in q["pairs"]:
            def prompt(left, right):
                message = dict(database=q["db"], schema=pack["schemas"][q["db"]],
                               question=q["question"], evidence=q["evidence"],
                               candidate_A=texts[left], candidate_B=texts[right])
                return pack["system"] + USER + compact(message) + SUFFIX
            canon, reverse = prompt(a, b), prompt(b, a)
            assert sorted([a, b]) == [i, j] and digest(canon.encode()) == stamp
            old = dict(id=pid, i=i, j=j, a=a, b=b, prompt_sha256=stamp, db=q["db"],
                       question=q["id"], prompt=canon)
            recovered.append(old)
            pairs.append(dict(id=pid, i=i, j=j, a=a, b=b, qid=q["id"], db=q["db"],
                              prompt=canon, reverse=reverse, prompt_sha256=stamp,
                              reverse_sha256=digest(reverse.encode())))
        questions.append(Question(q["id"], q["db"], texts, q["labels"], pairs))
    data = "".join(compact(p) + "\n" for p in sorted(recovered, key=lambda r: r["id"]))
    assert digest(data.encode()) == SOURCE_PROMPTS
    assert len(questions) == 132 and len(recovered) == 1129
    assert len({q.db for q in questions}) == 11 and sum(len(q.texts) for q in questions) == 605
    return questions


@cache
def edges(n):
    return tuple(combinations(range(n), 2))


@cache
def champions(n, state):
    """All feasible Copeland champions, with ties broken by first source position."""
    if 0 in state:
        k = state.index(0)
        return (champions(n, state[:k] + (1,) + state[k + 1:]) |
                champions(n, state[:k] + (-1,) + state[k + 1:]))
    wins = [0] * n
    for (i, j), sign in zip(edges(n), state, strict=True):
        wins[i if sign == 1 else j] += 1
    return frozenset([wins.index(max(wins))])


def winner(q, judgments):
    wins = [0] * len(q.texts)
    for p in q.pairs:
        wins[judgments[p["id"]]] += 1
    return wins.index(max(wins))


def smoke_panel(panel):
    """Singleton, short/long input and a question with a nontrivial result certificate."""
    pairs = [p for q in panel for p in q.pairs]
    short, long = (f(pairs, key=lambda p: len(p["prompt"].encode())) for f in (min, max))
    ids = {short["qid"], long["qid"], next(q.qid for q in panel if len(q.texts) == 1),
           next(q.qid for q in panel if 1 < len(set(q.labels)) < len(q.texts))}
    return [q for q in panel if q.qid in ids]
