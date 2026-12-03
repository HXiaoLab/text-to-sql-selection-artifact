"""Exact hard certificates and unit-cost score planners. Positions are zero based."""
from functools import cache

SUPPORT = (0.0, 0.5, 1.0)
TOL = 1e-12


class Planner:
    def __init__(self, labels, probabilities):
        self.labels = tuple(labels)
        self.p = tuple(probabilities)
        self.n = len(labels)
        assert self.n == len(self.p) and self.n > 0
        assert all(len(p) == 3 and min(p) >= 0 and abs(sum(p)-1) < TOL for p in self.p)
        self.start = ((1 << self.n) - 1, self.n, -1.0)
        # Caches belong to this request; no earlier question's planning is free.
        self.winners = cache(self.winners)
        self.label_count = cache(self.label_count)
        self.adaptive = cache(self.adaptive)
        self._mass = cache(self._mass)
        self._static = cache(self._static)

    def advance(self, state, i, score):
        mask, best, value = state
        assert mask & (1 << i) and 0 <= score <= 1
        mask ^= 1 << i
        if score > value or (score == value and i < best):
            return mask, i, score
        return mask, best, value

    def unread(self, mask):
        return (i for i in range(self.n) if mask & (1 << i))

    def winners(self, state):
        """Possible original winning positions over the entire unread score box."""
        mask, best, value = state
        unread = tuple(self.unread(mask))
        if value == 1:
            return tuple(i for i in unread if i < best) + (best,)
        if best == self.n:
            return unread
        # For a zero incumbent an earlier unread zero wins even at the lower vertex.
        if value > 0 or not unread or best < unread[0]:
            return unread + (best,)
        return unread

    def label_count(self, state):
        return len({self.labels[i] for i in self.winners(state)})

    def children(self, state, i):
        return [(p, self.advance(state, i, score))
                for p, score in zip(self.p[i], SUPPORT) if p > 0]

    def adaptive(self, state):
        if self.label_count(state) == 1:
            return 0.0, -1
        candidates = sorted(i for i in self.winners(state) if state[0] & (1 << i))
        minimum, choice = float("inf"), -1
        for i in candidates:
            cost = 1 + sum(p * self.adaptive(child)[0] for p, child in self.children(state, i))
            if cost < minimum - TOL:
                minimum, choice = cost, i
        return minimum, choice

    def greedy(self, state):
        """One-step stopping probability, remaining label count, remaining contender count."""
        best_key, choice = None, -1
        for i in sorted(self.winners(state)):
            if not state[0] & (1 << i):
                continue
            children = self.children(state, i)
            key = tuple(round(v, 12) for v in (
                -sum(p for p, s in children if self.label_count(s) == 1),
                sum(p * self.label_count(s) for p, s in children),
                sum(p * len(self.winners(s)) for p, s in children)))
            if best_key is None or key < best_key:
                best_key, choice = key, i
        return choice

    def _mass(self, mask):
        """Distribution of best observed (position, value) after a fixed read subset."""
        if mask == self.start[0]:
            return {(self.n, -1.0): 1.0}
        observed = self.start[0] ^ mask
        bit = observed & -observed
        i = bit.bit_length() - 1
        previous = mask | bit
        mass = {}
        for (best, value), weight in self._mass(previous).items():
            for probability, child in self.children((previous, best, value), i):
                key = child[1:]
                mass[key] = mass.get(key, 0) + weight * probability
        return mass

    def _static(self, mask):
        if not mask:
            return 0.0, ()
        # A fixed permutation pays for its next item exactly when the prefix has
        # not certified the answer. Monotonicity makes this unconditional mass.
        survival = sum(weight for (best, value), weight in self._mass(mask).items()
                       if self.label_count((mask, best, value)) > 1)
        if not survival:
            return 0.0, tuple(self.unread(mask))
        best_cost, order = float("inf"), None
        for i in self.unread(mask):
            remaining, suffix = self._static(mask ^ (1 << i))
            cost = survival + remaining
            if cost < best_cost - TOL:
                best_cost, order = cost, (i,) + suffix
        return best_cost, order

    def static_order(self):
        return self._static(self.start[0])
