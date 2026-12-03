"""Independent small-pool checks of bounded scalar purchase and original source ties."""
import argparse
import hashlib
import importlib.util
import json
from fractions import Fraction
from functools import lru_cache
from itertools import permutations, product
from pathlib import Path

UNKNOWN = None
HALF = Fraction(1, 2)
SUPPORT = (0, HALF, 1)
# Includes off-prior observations and interior completions.
GRID = (0, Fraction(1, 3), HALF, Fraction(2, 3), 1)
PROBABILITIES = tuple(tuple(Fraction(k, 8) for k in p) for p in
                      ((4, 1, 3), (2, 5, 1), (4, 2, 2)))


def replace(state, i, value):
    return state[:i] + (value,) + state[i + 1:]


@lru_cache(None)
def completions(state):
    return tuple(product(*[GRID if x is UNKNOWN else (x,) for x in state]))


def winner(full):
    return max(range(len(full)), key=full.__getitem__)


@lru_cache(None)
def possible(state):
    return frozenset(winner(full) for full in completions(state))


def endpoint_witnesses(state):
    base = tuple(0 if v is UNKNOWN else v for v in state)
    return {winner(base)} | {winner(replace(base, i, 1)) for i, v in enumerate(state)
                            if v is UNKNOWN}


@lru_cache(None)
def decided(state, labels):
    return len({labels[i] for i in possible(state)}) == 1


@lru_cache(None)
def relevant(state, labels, i):
    # Test exact logical irrelevance on the grid. For the ternary example the
    # grid has each score threshold and an interior point in both open gaps.
    for full in completions(state):
        if labels[winner(replace(full, i, 0))] != labels[winner(replace(full, i, 1))]:
            return True
    return False


def decision_trees():
    # Enumerate all full, deterministic adaptive trees for m=3: first slot,
    # then independent choices of which remaining slot goes first at each of
    # the three branches. The last slot is forced. We apply hard stopping below.
    for i in range(3):
        for branches in product([j for j in range(3) if j != i], repeat=3):
            yield i, branches


def cost(labels, tree, histogram, static=False, skip=True):
    total = Fraction()
    for full in product(SUPPORT, repeat=len(labels)):
        probability = Fraction(1)
        for row, outcome in zip(histogram, full):
            probability *= row[SUPPORT.index(outcome)]
        state = (None,) * len(labels)
        count = 0
        while not decided(state, labels):
            if static:
                i = next(i for i in tree if state[i] is None and (not skip or relevant(state, labels, i)))
            else:
                first, second = tree
                if count == 0:
                    i = first
                elif count == 1:
                    i = second[SUPPORT.index(full[first])]
                else:
                    i = state.index(None)
            state = replace(state, i, full[i])
            count += 1
        assert labels[winner(full)] == labels[next(iter(possible(state)))]
        total += probability * count
    return total


def compare_independent_trees(planner_class=None):
    records = []
    half, third = HALF, Fraction(1, 3)
    priors = (PROBABILITIES, ((third, third, third),) * 3,
              ((half, 0, half), (1, 0, 0), (0, half, half)))
    for labels in ((0, 0, 0), (0, 0, 1), (0, 1, 0), (0, 1, 1), (0, 1, 2)):
        for hist in priors:
            trees = sorted((cost(labels, tree, hist), tree) for tree in decision_trees())
            fixed = sorted((cost(labels, p, hist, static=True), p) for p in permutations(range(3)))
            literal = min((cost(labels, p, hist, static=True, skip=False), p) for p in permutations(range(3)))
            if planner_class:
                pl = planner_class(labels, tuple(tuple(float(v) for v in row) for row in hist))
                static_cost, static_order = pl.static_order()
                assert abs(static_cost - float(literal[0])) < 1e-8
                assert cost(labels, static_order, hist, static=True, skip=False) == literal[0]
                value, choice = pl.adaptive(pl.start)
                assert abs(float(trees[0][0]) - value) < 1e-8, (labels, value, trees[0])
                if trees[0][0] == 0:
                    assert choice == -1
                else:
                    assert choice in [tree[0] for c, tree in trees if c == trees[0][0]]
            records.append((labels, hist, trees[0], fixed))
    witness = next(r for r in records if r[0] == (0, 0, 1) and r[1] == PROBABILITIES)
    assert witness[2][0] == Fraction(55, 32)
    assert witness[3][0][0] == Fraction(57, 32)
    other_labels = (0, 1, 1)
    other_hist = tuple(tuple(Fraction(k,n) for k in row)
                       for n,row in ((4,(1,1,2)),(5,(2,1,2)),(5,(1,3,1))))
    other_trees = sorted((cost(other_labels,t,other_hist),t) for t in decision_trees())
    other_static = sorted((cost(other_labels,p,other_hist,static=True), p)
                          for p in permutations(range(3)))
    assert other_trees[0][0] == Fraction(17,10) and other_static[0][0] == Fraction(7,4)
    assert all(t[0] == 0 and t[1][:2] == (2,1) for c,t in other_trees if c == other_trees[0][0])
    other = dict(source_labels=list(other_labels), probabilities=[[str(v) for v in row] for row in other_hist],
                 expected_adaptive=str(other_trees[0][0]), expected_best_static_pruning_all_irrelevant=str(other_static[0][0]),
                 first_slot=1, next_at_zero=3, next_at_half=2, stop_at_one=True)
    if planner_class:
        pl = planner_class(other_labels,tuple(tuple(float(z) for z in r) for r in other_hist))
        value, i = pl.adaptive(pl.start)
        assert i == 0 and abs(value - 1.7) < 1e-8
        assert [pl.adaptive(pl.advance(pl.start,i,v))[1] for v in SUPPORT] == [2,1,-1]
    return dict(configurations=len(records), second_witness=other, full_adaptive_trees_per_configuration=24,
                static_priorities_per_configuration=6,
                witness=dict(source_labels=list(witness[0]), probabilities_over_8=[[4, 1, 3], [2, 5, 1], [4, 2, 2]],
                             expected_adaptive=str(witness[2][0]),
                             expected_best_static_pruning_all_irrelevant=str(witness[3][0][0]),
                             static_priority_costs=[dict(order=[i+1 for i in order], cost=str(c))
                                                    for c, order in witness[3]]))


def off_support_continuations(planner_class):
    if planner_class is None:
        return 0
    checks=0
    for labels in ((0,0,1), (0,1,0), (0,1,2)):
        pl = planner_class(labels, tuple(tuple(float(z) for z in r) for r in PROBABILITIES))
        for first, score in product(range(3), (Fraction(1,3), Fraction(2,3))):
            state = replace((None,)*3, first, score)
            remaining = tuple(i for i in range(3) if i != first)
            # With two unread variables the first choice fixes the whole tree.
            bills = []
            for i,j in permutations(remaining):
                expected = Fraction()
                for v,p in zip(SUPPORT,PROBABILITIES[i]):
                    for w,q in zip(SUPPORT,PROBABILITIES[j]):
                        count = 0
                        intermediate = state
                        for k,x in ((i,v),(j,w)):
                            if decided(intermediate, labels):
                                break
                            intermediate = replace(intermediate, k, x)
                            count += 1
                        expected += p*q*count
                bills.append(expected)
            observed = pl.advance(pl.start,first,float(score))
            assert abs(pl.adaptive(observed)[0] - float(min(bills))) < 1e-8
            checks += 1
    return checks


def check_states(planner_class):
    states = 0
    comparisons = 0
    certs = 0
    observations = (None, 0, Fraction(1, 3), HALF, 1)
    for n in range(1, 5):
        for state in product(observations, repeat=n):
            expected = possible(state)
            assert expected == endpoint_witnesses(state), (state, expected)
            states += 1
        if planner_class is None:
            continue
        for labels in (tuple(range(n)), tuple(i % 2 for i in range(n))):
            pl = planner_class(labels, ((0.25, 0.5, 0.25),) * n)
            for state in product(observations, repeat=n):
                actual = pl.start
                for i,v in reversed(list(enumerate(state))):
                    if v is not None:
                        actual = pl.advance(actual, i, float(v))
                assert set(pl.winners(actual)) == possible(state), (state, pl.winners(actual), possible(state))
                val, action = pl.adaptive(actual)
                assert (action == -1) == decided(state,labels), (labels, state, val, action)
                if action != -1:
                    assert state[action] is None and val >= 1
                comparisons += 1
                certs += action == -1
    return dict(raw_states=states, production_winner_and_stopping_checks=comparisons,
                production_certified_states=certs,
                completion_grid=[str(x) for x in GRID], observed_grid=['unread','0','1/3','1/2','1'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--planner',type=Path,help='Path to planner.py, for cross-implementation checks')
    args=parser.parse_args()
    cls = None
    if args.planner:
        spec = importlib.util.spec_from_file_location('checked_planner', args.planner)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cls = mod.Planner
    out = dict(certificate=check_states(cls),tree=compare_independent_trees(cls),
               off_support_expected_cost_checks=off_support_continuations(cls))
    if args.planner:
        out['planner_sha256'] = hashlib.sha256(args.planner.read_bytes()).hexdigest()
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
