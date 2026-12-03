"""Replay fixed certificate purchases, then select policies by whole-database validation."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
import random
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ART = Path(os.environ.get("SQL_IDENTITY_ARTIFACT", HERE.parents[2])).resolve()
BIRD = ART / "new/bird-vote-transfer"
sys.dont_write_bytecode = True
sys.path.insert(0, str(ART / "policies"))
from voting import certificates

INPUT = {
    "spider": ART / "tapes/vote.jsonl.gz",
    "bird": BIRD / "tape.jsonl.gz",
    "policy": ART / "policies/voting.py",
    "bird_bills": BIRD / "expected/bills.csv.gz",
    "spider_bills": ART / "measurements/vote.csv.gz",
}
if not INPUT["spider_bills"].is_file():
    INPUT["spider_bills"] = ART.parent / "preprint/anc/vote.csv.gz"
EXPECTED = {
    "spider": "5fa63c4b7b1df32176c544decdaf204fd3cc9e29dc8f54539d930656b2dcd3af",
    "bird": "bef85833ea379b55a2042572d00e0368490d4058d403c77f1db388a61ebc75d9",
    "policy": "ecf09647c861169f5940883c307f66551219d921ca522df89e7a0b427302c1f4",
    "bird_bills": "877e4b44ac4c7f76a03451e21c61ed079825243c001fdf4f387e0a5974f73b95",
    "spider_bills": "0ebba9a1ef5a9ec2c1b84daa563a959a57eff51cf857e9e88f4db822c0bccc21",
}
POLICIES = ["frequency", "first_frequency", "source", "interleave",
            *[f"prefix{k}" for k in range(2, 7)], *[f"margin{k}" for k in range(1, 6)]]
MENU = {"published": POLICIES[:3], "expanded": POLICIES}
PANELS = ("Spider", "BIRD", "BIRD_native")
PUBLIC = ("form", "lexical", "shape", "safe", "ordered")


def read_tape(path):
    with gzip.open(path, "rt") as stream:
        yield from map(json.loads, stream)


def check_ledger():
    expected = {}
    spider_order = {("cold", "first"): "source", ("cold", "freq"): "frequency",
                    ("first", "freq"): "first_frequency"}
    with gzip.open(INPUT["spider_bills"], "rt") as stream:
        for b in csv.DictReader(stream):
            policy = spider_order.get((b["cache"], b["plan"]))
            if b["size"] == "7" and policy is not None:
                expected["Spider", int(b["question"]), policy] = tuple(
                    int(b["build_x"]) + int(b[k]) for k in ("g_x", "r_x"))
    bird_order = {("cold", "source"): "source", ("cold", "frequency"): "frequency",
                  ("first", "frequency"): "first_frequency"}
    with gzip.open(INPUT["bird_bills"], "rt") as stream:
        for b in csv.DictReader(stream):
            policy = bird_order.get((b["cache"], b["order"]))
            if policy is not None:
                panel = "BIRD" if b["interface"] == "spider" else "BIRD_native"
                expected[panel, int(b["q"]), policy] = tuple(int(b["build"]) + int(b[k]) for k in ("G", "R"))
    assert len(expected) == (2147 + 2 * 1534) * 3
    return expected


def rows():
    for q in read_tape(INPUT["spider"]):
        if q["size"] == 7:
            yield "Spider", q["question"], str(q["cluster"]), q, q["u"]
    for q in read_tape(INPUT["bird"]):
        for panel, method in (("BIRD", "spider"), ("BIRD_native", "bird")):
            obs = [dict(v[method], shape=v["shape"]) for v in q["u"]]
            yield panel, q["id"], q["db"], q, obs


def replay_row(panel, q, obs, fallback_rng):
    # Reference computation reads the entire tape; the policy sees only gated fields.
    slots = q["slots"]
    assert len(slots) == 8
    mass = Counter(obs[i]["native"] for i in slots if obs[i]["native"] >= 0)
    winner = next((i for i in slots if mass and mass[obs[i]["native"]] == max(mass.values())), -1)
    if panel == "Spider":
        assert winner == q["native_rep"] and q["author_match"]
    delivered = fallback_rng.choice(slots) if winner < 0 and panel == "BIRD_native" else winner
    target = obs[delivered] if delivered >= 0 else None

    # Every public key and its multiplicity can be constructed without a paid outcome.
    key_counts = Counter(obs[i]["lexical"] for i in slots)
    representative = {}
    for i in slots:
        representative.setdefault(obs[i]["lexical"], i)
    reps = list(representative.values())
    weights = list(key_counts.values())
    full = [dict(obs[i], ordered=q["ordered"]) for i in reps]
    for i in slots:
        anchor = obs[representative[obs[i]["lexical"]]]
        assert (obs[i]["native"], obs[i]["full"]) == (anchor["native"], anchor["full"])
    dynamic = q["clock"] or q["unordered_limit"]
    public = [{k: item[k] for k in PUBLIC} for item in full]
    n = len(full)
    all_mask = (1 << n) - 1

    @lru_cache(None)
    def cert(mask):
        view = [item if mask & (1 << i) else public[i] for i, item in enumerate(full)]
        return certificates(view, weights, mask, dynamic)

    def check_pick(mask, pick, tag):
        if pick < 0:
            assert mask == all_mask and winner < 0
            # Both contracts use the same pinned fallback as the exhaustive run.
            return delivered
        assert target is not None
        result = full[pick]
        same_sql = result["form"] == target["form"]
        if panel != "Spider":
            hashes = q["raw_hashes"] if panel == "BIRD_native" else q["form_hashes"]
            assert same_sql == (hashes[reps[pick]] == hashes[delivered])
        if not same_sql:
            assert tag == "G" and not dynamic
            assert result["fstatus"] == target["fstatus"] == "ok" and result["full"] == target["full"] >= 0
        return reps[pick]

    _, all_g, all_r = cert(all_mask)
    assert all_g is not None and all_r is not None
    check_pick(all_mask, all_g, "G")
    check_pick(all_mask, all_r, "R")
    frequency = sorted(range(n), key=lambda i: (-weights[i], i))
    source = list(range(n))
    schedules = {"frequency": frequency, "source": source, "interleave": frequency}
    def prefix(k):
        return source[:k] + [i for i in frequency if i >= k]
    schedules["first_frequency"] = prefix(1)
    for k in range(2, 7):
        schedules[f"prefix{k}"] = prefix(k)
    for k in range(1, 6):
        schedules[f"margin{k}"] = prefix(1) if max(weights) - weights[0] <= k else frequency
    bills = {}
    for name in POLICIES:
        order = schedules[name]
        assert sorted(order) == source
        mask = 0
        first_g = None
        for n_paid in range(n + 1):
            assert n_paid == mask.bit_count()
            weak, g, r = cert(mask)
            if g is not None and first_g is None:
                check_pick(mask, g, "G")
                first_g = n_paid
            if r is not None:
                check_pick(mask, r, "R")
                assert first_g is not None
                bills[name] = (first_g, n_paid)
                break
            rank = source if name == "interleave" and weak is not None else order
            purchase = next(i for i in rank if not mask & (1 << i))
            mask |= 1 << purchase
        assert name in bills
    return bills, delivered


def csv_bytes(header, rows):
    buf = io.StringIO(newline="")
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(header)
    out.writerows(rows)
    return buf.getvalue().encode()


# Indices of W have dimensions databases, policies, contracts. A resampled
# database may occur several times; its copies stay together when held out.
def statistics(W, counts, ids, panel, menu, bootstrap=True):
    names = MENU[menu]
    W = W[:, :len(names), :]
    costs = W.sum(axis=0)
    def one(g, r, shared, cost):
        return np.array([cost[g, 0], cost[r, 1], cost[r, 0], cost[g, 1],
                         cost[shared, 0], cost[shared, 1], cost[0, 0], cost[0, 1]])
    def choose(cost):
        return (cost[:, 0].argmin(), cost[:, 1].argmin(), cost.sum(axis=1).argmin())
    index_g, index_r, index_shared = choose(costs)
    def winners(a):
        return [name for i, name in enumerate(names) if a[i] == a.min()]
    def totals(x):
        g, r, g_other, r_other, shared_g, shared_r, base_g, base_r = map(int, x)
        return dict(G=g, R=r, G_using_R=g_other, R_using_G=r_other,
                    G_cross_excess=g_other-g, R_cross_excess=r_other-r,
                    G_saved_vs_frequency=base_g-g, R_saved_vs_frequency=base_r-r,
                    shared_G=shared_g, shared_R=shared_r, shared_pair=shared_g+shared_r,
                    separate_pair=g+r, shared_minus_separate=shared_g+shared_r-g-r, R_minus_G=r-g)
    whole = dict(G_policies=winners(costs[:, 0]), R_policies=winners(costs[:, 1]),
                 shared_policies=winners(costs.sum(axis=1)),
                 **totals(one(index_g, index_r, index_shared, costs)))
    held = []
    cumulative = np.zeros(8, dtype=np.int64)
    for i, db in enumerate(ids):
        g, r, s = choose(costs-W[i])
        x = one(g, r, s, W[i])
        cumulative += x
        held.append(dict(panel=panel, menu=menu, db=db, n=int(counts[i]), G_policy=names[g],
                         R_policy=names[r], shared_policy=names[s], **totals(x)))
    result = dict(whole=whole, leave_db_out=totals(cumulative))
    if not bootstrap:
        return result, held
    # Refit all choices within each draw for both in-sample and held-DB summaries.
    rng = np.random.default_rng(20261203)
    d = len(ids)
    draws = 20000
    terms = {key: [] for key in ["whole", "leave_db_out"]}
    for start in range(0, draws, 256):
        weights = rng.multinomial(d, [1/d]*d, size=min(draws-start, 256))
        assert (weights > 0).sum(axis=1).min() >= 2
        total_n = weights @ counts
        all_costs = (weights @ W.reshape(d, -1)).reshape(-1, len(names), 2)
        def evaluate(train, test):
            g = train[..., 0].argmin(axis=-1)
            r = train[..., 1].argmin(axis=-1)
            s = train.sum(axis=-1).argmin(axis=-1)
            def pick(index, contract):
                return np.take_along_axis(test[..., contract], index[..., None], axis=-1)[..., 0]
            return np.stack([pick(r, 0)-pick(g, 0), pick(g, 1)-pick(r, 1),
                             pick(s, 0)+pick(s, 1)-pick(g, 0)-pick(r, 1),
                             test[..., 0, 0]-pick(g, 0), test[..., 0, 1]-pick(r, 1)], axis=-1)
        full_dif = evaluate(all_costs, all_costs)
        left = all_costs[:, None] - weights[..., None, None]*W
        test = np.broadcast_to(W, left.shape)
        held_dif = (evaluate(left, test)*weights[..., None]).sum(axis=1)
        terms["whole"].append(100*full_dif/total_n[:, None])
        terms["leave_db_out"].append(100*held_dif/total_n[:, None])
    keys = ["G_cross_excess", "R_cross_excess", "shared_minus_separate",
            "G_saved_vs_frequency", "R_saved_vs_frequency"]
    for scope, values in terms.items():
        interval = np.percentile(np.concatenate(values), [2.5, 97.5], axis=0).T
        result[scope]["per100_ci95"] = {k: [round(float(v), 5) for v in interval[i]]
                                         for i, k in enumerate(keys)}
    return result, held


def run(dest):
    for name, path in INPUT.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == EXPECTED[name], path
    expected = check_ledger()
    rng = random.Random(42)
    compressed = []
    groups = defaultdict(Counter)
    counts = Counter()
    expected_ref = {}
    with gzip.open(INPUT["bird_bills"], "rt") as stream:
        for b in csv.DictReader(stream):
            if b["cache"] == "cold" and b["order"] == "source":
                expected_ref["BIRD" if b["interface"] == "spider" else "BIRD_native", int(b["q"])] = int(b["exhaustive"])
    for panel, qid, db, q, obs in rows():
        bills, delivered = replay_row(panel, q, obs, rng)
        if panel != "Spider":
            assert delivered == expected_ref.pop((panel, qid))
        counts[panel, db] += 1
        for policy in POLICIES[:3]:
            assert bills[policy] == expected.pop((panel, qid, policy)), (panel, qid, policy)
        compressed.append([panel, qid, db, *[v for p in POLICIES for v in bills[p]]])
        for p in POLICIES:
            for ci, v in enumerate(bills[p]):
                groups[panel, db][p, ci] += v
    assert not expected and not expected_ref
    dest.mkdir(parents=True, exist_ok=True)
    data = csv_bytes(["panel", "question", "db", *[f"{p}_{c}" for p in POLICIES for c in "GR"]], compressed)
    with (dest/"bills.csv.gz").open("wb") as buf, gzip.GzipFile(filename="", fileobj=buf, mode="wb", mtime=0) as f:
        f.write(data)
    summary = {}
    by_policy = []
    folds = []
    for panel in PANELS:
        dbs = sorted(db for lab, db in counts if lab == panel)
        nr = np.array([counts[panel, db] for db in dbs])
        assert (len(dbs), int(nr.sum())) == ((40, 2147) if panel == "Spider" else (11, 1534))
        W = np.array([[[groups[panel, db][p, ci] for ci in range(2)] for p in POLICIES] for db in dbs])
        A = W.sum(axis=0)
        summary[panel] = dict(n=int(nr.sum()), databases=len(dbs),
                              costs={p: dict(G=int(g), R=int(r)) for p, (g, r) in zip(POLICIES, A)})
        for i, db in enumerate(dbs):
            for j, p in enumerate(POLICIES):
                by_policy.append([panel, db, nr[i], p, *W[i, j]])
        for menu in MENU:
            stats, details = statistics(W, nr, dbs, panel, menu)
            summary[panel][menu] = stats
            folds.extend(details)
    (dest/"by_database.csv").write_bytes(csv_bytes(["panel", "db", "n", "policy", "G", "R"], by_policy))
    (dest/"heldout.csv").write_bytes(csv_bytes(list(folds[0]), [list(f.values()) for f in folds]))
    (dest/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print({p: {k: (summary[p][k]["whole"]["G_policies"], summary[p][k]["whole"]["R_policies"],
                     summary[p][k]["leave_db_out"]["shared_minus_separate"]) for k in MENU} for p in PANELS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE)
    run(parser.parse_args().out)
