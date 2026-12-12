"""Bound-order float32 stopping rule for the two approximation controls."""
import math
import struct
from collections import defaultdict

CONTRACTS = ("G", "R")


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def twice_ulp(x):
    bits = struct.unpack("<I", struct.pack("<f", x))[0]
    return 2 * (struct.unpack("<f", struct.pack("<I", bits + 1))[0] - x)


class Visible:
    """Static inputs available to all ordering rules before any score purchases."""
    def __init__(self, question):
        slots = question["slots"]
        self.keys = question["tokens"]
        self.prior = [f32(s["prior"]) for s in slots]
        self.members = defaultdict(list)
        for j, key in enumerate(self.keys):
            self.members[key].append(j)
        text = [s["sha"] for s in slots]
        result = [("answer", s["ord"])
                  if s["status"] == "ok" and not s["volatile"] and not s["unordered_limit"]
                  else ("text", s["sha"]) for s in slots]
        self.labels = {"G": result, "R": text}
        self.source = list(range(len(slots)))
        self.high_first = sorted(self.source, key=lambda i: (-self.prior[i], i))

    def viable(self, observed):
        incumbent = max(observed, key=lambda j: (observed[j], -j), default=None)
        floor = (-math.inf, -len(self.keys)) if incumbent is None else (observed[incumbent], -incumbent)
        viable = [] if incumbent is None else [incumbent]
        for members in self.members.values():
            if members[0] in observed:
                continue
            top = max(self.prior[j] for j in members)
            eps = math.inf if incumbent is None else twice_ulp(max(abs(floor[0]), abs(top)))
            earliest_bound = -math.inf
            for j in members:
                bound = self.prior[j]
                if bound > earliest_bound and top - bound <= eps and (bound, -j) > floor:
                    viable.append(j)
                earliest_bound = max(earliest_bound, bound)
        return incumbent, viable

    def next_slot(self, rule, viable, incumbent, observed):
        if rule == "prior" or rule == "source":
            order = self.high_first if rule == "prior" else self.source
            return next(i for i in order if i not in observed)
        raise ValueError(rule)


def serve(view, rule, purchase):
    """One purchase path, with the earliest stopping prefix recorded for each contract."""
    observed = {}
    decisions = {}
    trace = []
    while len(decisions) != len(CONTRACTS):
        incumbent, viable = view.viable(observed)
        output = min(viable)
        for contract, labels in view.labels.items():
            if contract not in decisions and all(labels[j] == labels[output] for j in viable):
                decisions[contract] = (len(trace), output)
        if len(decisions) == len(CONTRACTS):
            break
        chosen = view.next_slot(rule, viable, incumbent, observed)
        key = view.keys[chosen]
        assert chosen not in observed
        logp = purchase(key)
        trace.append(chosen)
        for j in view.members[key]:
            observed[j] = f32(view.prior[j] + logp)
    assert decisions["G"][0] <= decisions["R"][0]
    return decisions, trace
