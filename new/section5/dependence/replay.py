"""Cross-fit a matched-marginal latent question model and replay hard delivery."""
import argparse
from collections import Counter, defaultdict
from functools import cache
import gzip
import hashlib
import json
from math import log, prod
from pathlib import Path

from planner import Planner, SUPPORT, TOL

ENDPOINTS = ("materialized", "guarded", "text")
HASHES = {
    "paired.json.gz": "94754a5b6b63c8a378ad5532ab8de998fab67a5e51d928247f197c38065ed989",
    "capture.json.gz": "2a78317c93482945fffedaffe9f130358bb7bc19f10780d7b8397478623afc0e",
    "scores.json": "b0b94046b97089a13e3aeeb252bcdacef1dc45eed18909fc0b94a662734227c2",
}


def read_evidence(artifact):
    directory = artifact / "new/bird-purchase-order/evidence"
    for name, digest in HASHES.items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest
    with gzip.open(directory / "paired.json.gz", "rt") as stream:
        return json.load(stream)


def category(s):
    return 0 if s == 0 else (2 if s == 1 else 1)


def labels_for(row, endpoint):
    if endpoint == "text":
        return tuple(range(len(row["source_order"])))
    return tuple(map(tuple, row["endpoints"][endpoint]["labels_in_source_order"]))


def features(row, endpoint):
    labels = labels_for(row, endpoint)
    return [(i, labels.count(s) > 1) for i, s in enumerate(labels)]


def regularize(counts, pseudo):
    denom = sum(counts.values()) + sum(pseudo)
    return tuple((counts[k] + pseudo[k]) / denom for k in range(3))


def marginal_fit(examples):
    pooled = Counter()
    ranks = defaultdict(Counter)
    groups = defaultdict(Counter)
    for keys, vector in examples:
        for key, k in zip(keys, vector):
            pooled[k] += 1
            ranks[key[0]][k] += 1
            groups[key][k] += 1
    global_prior = regularize(pooled, (1, 1, 1))
    result = {}
    for i in range(8):
        rank_prior = regularize(ranks[i], [6*x for x in global_prior])
        for shared in (True, False):
            result[i, shared] = regularize(groups[i, shared], [6*x for x in rank_prior])
    return result


def components(marginals, strength):
    w = strength * min(p[0] for p in marginals)
    ordinary = tuple(((p[0]-w)/(1-w), p[1]/(1-w), p[2]/(1-w)) for p in marginals)
    return w, ordinary


def likelihood(marginals, vector, strength):
    w, ordinary = components(marginals, strength)
    return (1-w) * prod(p[k] for p, k in zip(ordinary, vector)) + (w if not any(vector) else 0)


def fit(training, endpoint):
    examples = [(features(r, endpoint), tuple(map(category, r["scores_in_source_order"])))
                for r in training]
    model = marginal_fit(examples)
    vectors = [(tuple(model[key] for key in keys), v) for keys, v in examples]
    best_likelihood = float("-inf")
    best_t = None
    for percent in range(100):
        t = percent / 100
        ll = sum(log(likelihood(p, v, t)) for p, v in vectors)
        if ll > best_likelihood + TOL:
            best_likelihood, best_t = ll, t
    return model, best_t


class JointPlanner(Planner):
    """The observed subset and whether any paid score was positive suffice for Bayes."""
    def __init__(self, labels, marginals, strength):
        super().__init__(labels, marginals)
        self.w, self.ordinary = components(marginals, strength)
        self.zero_posterior = cache(self.zero_posterior)

    def zero_posterior(self, unread):
        observation = prod(p[0] for i, p in enumerate(self.ordinary) if not unread & (1 << i))
        return self.w / (self.w + (1-self.w)*observation)

    def prediction(self, state, i):
        if self.w == 0:
            return self.p[i]
        weight = self.zero_posterior(state[0]) if state[2] <= 0 else 0
        z, m, o = self.ordinary[i]
        return (weight + (1-weight)*z, (1-weight)*m, (1-weight)*o)

    def children(self, state, i):
        return [(p, self.advance(state, i, s))
                for p, s in zip(self.prediction(state, i), SUPPORT) if p > 0]

    def adaptive(self, state):
        if self.label_count(state) == 1:
            return 0.0, -1
        best_cost, choice = float("inf"), -1
        for i in self.unread(state[0]):
            cost = 1 + sum(p*self.adaptive(child)[0] for p, child in self.children(state, i))
            if cost < best_cost - TOL:
                best_cost, choice = cost, i
        return best_cost, choice

    def greedy(self, state):
        def key(i):
            children = self.children(state, i)
            return tuple(round(x, 12) for x in (
                -sum(p for p, child in children if self.label_count(child) == 1),
                sum(p*self.label_count(child) for p, child in children),
                sum(p*len(self.winners(child)) for p, child in children)))
        return min(self.unread(state[0]), key=key)


def source_singleton(labels):
    src = tuple(range(len(labels)))
    other = [i for i in src if labels[i] != labels[0]]
    if len(src) >= 3 and len(other) == 1:
        return (other[0],) + tuple(i for i in src if i != other[0])
    return src


def serve(planner, policy, read):
    state = planner.start
    fixed = tuple(range(planner.n))
    if policy == "singleton":
        fixed = source_singleton(planner.labels)
    if policy in ("fixed", "pruned"):
        _, fixed = planner.static_order()
    path = []
    while planner.label_count(state) > 1:
        if policy == "adaptive":
            _, i = planner.adaptive(state)
        elif policy == "greedy":
            i = planner.greedy(state)
        else:
            i = next(i for i in fixed if state[0] & (1 << i)
                     and (policy != "pruned" or i in planner.winners(state)))
        path.append(i)
        state = planner.advance(state, i, read(i))
    return path, min(planner.winners(state))


def prediction(model, vector):
    all_zero = model.w + (1-model.w) * prod(p[0] for p in model.ordinary)
    state = model.advance(model.start, 0, vector[0])
    conditional = [model.prediction(state, i)[category(vector[i])] for i in range(1, len(vector))]
    return dict(all_zero=all_zero, sibling_log_loss=-sum(map(log, conditional))/len(conditional))


def score_row(row, endpoint, model, strength):
    labels = labels_for(row, endpoint)
    marginals = tuple(model[k] for k in features(row, endpoint))
    vector = row["scores_in_source_order"]
    winner = max(range(len(vector)), key=vector.__getitem__)
    assert row["representative_slots"][winner] == row["reference_slot"]
    out = dict(q=row["q"], family=row["family"], endpoint=endpoint, all_zero=max(vector)==0,
               predictions={}, paths={}, expected={})
    for name, t in (("independent", 0), ("dependent", strength)):
        planner = JointPlanner(labels, marginals, t)
        out["predictions"][name] = prediction(planner, vector)
        initial = tuple(planner.prediction(planner.start, i) for i in range(len(vector)))
        assert max(abs(a-b) for m, p in zip(marginals, initial) for a, b in zip(m, p)) < 1e-12
        fx, _ = planner.static_order()
        ad, _ = planner.adaptive(planner.start)
        assert ad <= fx + 1e-9
        out["expected"][name] = dict(adaptive=ad, fixed=fx)
        policies = ["fixed", "pruned", "greedy", "adaptive"]
        if name == "independent":
            policies += ["source", "singleton"]
        for policy in policies:
            key = policy if policy in ("source", "singleton") else name+"_"+policy
            path, chosen = serve(planner, policy, vector.__getitem__)
            assert labels[chosen] == labels[winner]
            if policy in ("source", "singleton") and endpoint != "text":
                archived = row["endpoints"][endpoint]
                assert len(path) == archived["source_calls" if policy=="source" else "new_calls"]
            out["paths"][key] = path
    return out


def summarize(rows):
    n = len(rows)
    models = tuple(rows[0]["predictions"])
    arms = tuple(rows[0]["paths"])
    out = dict(n=n, actual_all_zero=sum(r["all_zero"] for r in rows), predictions={},
               calls={a:sum(len(r["paths"][a]) for r in rows) for a in arms})
    for m in models:
        probs = [(r["predictions"][m]["all_zero"], r["all_zero"]) for r in rows]
        out["predictions"][m] = dict(expected_all_zero=sum(p for p, _ in probs),
            all_zero_brier=sum((p-y)**2 for p,y in probs)/n,
            sibling_log_loss=sum(r["predictions"][m]["sibling_log_loss"] for r in rows)/n)
    out["paired_vs_dependent_adaptive"] = {}
    for a in arms:
        d = [len(r["paths"][a]) - len(r["paths"]["dependent_adaptive"]) for r in rows]
        out["paired_vs_dependent_adaptive"][a] = dict(saved=sum(x for x in d if x>0),
            added=-sum(x for x in d if x<0), saved_q=sum(x>0 for x in d), added_q=sum(x<0 for x in d))
    return out


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, allow_nan=False)+"\n")


def run(artifact, output):
    arrivals = read_evidence(artifact)
    measured = [r for r in arrivals if r["union_trigger"]]
    fallback = [r for r in arrivals if not r["union_trigger"]]
    assert len(arrivals)==1534 and len(measured)==180 and len({r["q"] for r in arrivals})==1534
    assert sum(len(r["scores_in_source_order"]) for r in measured)==977
    families = sorted({r["family"] for r in arrivals})
    assert len(families)==11
    report = dict(measured=len(measured), fallback=len(fallback), inputs=HASHES, endpoints={})
    records = []
    for ep in ENDPOINTS:
        folds = {}
        for family in families:
            train = [r for r in measured if r["family"]!=family]
            test = [r for r in measured if r["family"]==family]
            model, t = fit(train, ep)
            fold = [score_row(r, ep, model, t) for r in test]
            folds[family] = dict(training=len(train), strength=t, **summarize(fold))
            records.extend(fold)
        report["endpoints"][ep] = dict(folds=folds, **summarize([r for r in records if r["endpoint"]==ep]),
            fallback_zero=sum(len(set(labels_for(r,ep)))==1 for r in fallback))
    output.mkdir(parents=True, exist_ok=True)
    write_json(output/"summary.json",report)
    records.sort(key=lambda r: (r["q"],r["endpoint"]))
    with (output/"decisions.jsonl").open("w") as stream:
        for r in records:
            stream.write(json.dumps(r,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    run(args.artifact, args.output)
