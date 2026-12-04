"""Replay the frozen LEVER probe-and-lock study locally, using Python 3.10+."""
import math
from dataclasses import dataclass

from replay import CONTRACTS, RULES, Visible, f32
from router import Case, PARAMETERS, TIE_ORDER, fitted_tree, mask_paid, predict

DEPTHS = (0, 1, 2)


def representatives(view):
    """Earliest highest-prior representative within each key, then global prior order."""
    seen = set()
    order = []
    for j in view.high_first:
        key = view.keys[j]
        if key not in seen:
            seen.add(key)
            order.append(j)
    return order


def static_features(view, reps):
    top = reps[0]
    priors = view.prior
    g, r = view.labels["G"], view.labels["R"]
    g_count, r_count = len(set(g)), len(set(r))

    def other_label_gap(labels):
        other = next((j for j in reps if labels[j] != labels[top]), None)
        return math.inf if other is None else priors[top] - priors[other]

    return (
        len(view.keys), len(reps), r_count, g_count,
        sum(label[0] == "text" for label in g), top,
        len(reps) / len(view.keys), g_count / r_count,
        sum(g[j] == g[top] for j in reps) / len(reps),
        sum(r[j] == r[top] for j in reps) / len(reps),
        priors[top] - priors[reps[1]] if len(reps) > 1 else math.inf,
        other_label_gap(g), other_label_gap(r),
    )


@dataclass(frozen=True)
class Inputs:
    """Only information available at arrival, without stored scores, IDs or archive results."""
    view: Visible
    reps: list
    static: tuple


@dataclass
class Paid:
    observed: dict  # slot -> actual combined float32 score
    keys: list      # ordered distinct key ids
    values: list    # actual raw logyes, in purchase order

    def fork(self):
        return Paid(self.observed.copy(), self.keys.copy(), self.values.copy())

    def buy(self, view, key, lookup):
        members = view.members[key]
        assert members[0] not in self.observed and key not in self.keys
        value = lookup(key)
        self.keys.append(key)
        self.values.append(value)
        for member in members:
            self.observed[member] = f32(view.prior[member] + value)


def certificate(view, contract, paid):
    incumbent, viable = view.viable(paid.observed)
    first = min(viable)
    labels = view.labels[contract]
    stop = first if all(labels[j] == labels[first] for j in viable) else None
    return incumbent, viable, stop


def begin(inputs, contract, depth, lookup):
    """Charge each prefix key and evaluate the certificate before allowing a lock."""
    view = inputs.view
    paid = Paid({}, [], [])
    while True:
        incumbent, viable, stop = certificate(view, contract, paid)
        if stop is not None:
            return paid, stop, ()
        if len(paid.keys) == depth:
            break
        rep = inputs.reps[len(paid.keys)]
        paid.buy(view, view.keys[rep], lookup)

    paid_features = (math.inf,) * 5
    if depth:
        assert incumbent is not None
        labels = view.labels[contract]
        paid_features = (
            paid.values[0], paid.values[1] if depth == 2 else math.inf,
            len({view.keys[j] for j in viable}), len({labels[j] for j in viable}),
            sum(labels[j] == labels[incumbent] for j in viable) / len(viable),
        )
    features = inputs.static + paid_features
    assert len(features) == len(PARAMETERS["feature_names"])
    return paid, None, features


def finish(view, contract, rule, paid, lookup):
    start = len(paid.keys)
    while True:
        incumbent, viable, slot = certificate(view, contract, paid)
        if slot is not None:
            return dict(path=paid.keys[start:], slot=slot)
        j = view.next_slot(rule, viable, incumbent, paid.observed)
        paid.buy(view, view.keys[j], lookup)


def menu(inputs, bank, contract, depth):
    prefix, stop, features = begin(inputs, contract, depth, bank.__getitem__)
    entries = {}
    for rule in RULES:
        entries[rule] = (dict(path=[], slot=stop) if stop is not None else
                         finish(inputs.view, contract, rule, prefix.fork(), bank.__getitem__))
    return dict(probe=prefix.keys, values=prefix.values, prefix_slot=stop,
                features=list(features), menu=entries)


def deploy(inputs, contract, depth, models, policy, zero_rule, lookup):
    """Route from the actually paid lookup sequence; this function has no access to menu bills."""
    paid, stop, features = begin(inputs, contract, depth, lookup)
    if stop is not None:
        return None, paid.keys, paid.values, [], dict(path=[], slot=stop)
    prefix_keys = paid.keys.copy()
    prefix_values = paid.values.copy()
    if policy == "visible":
        rule = predict(models["visible"]["tree"], features)
    elif policy == "masked":
        rule = predict(models["masked"]["tree"], mask_paid(features))
    elif policy == "constant":
        rule = models["visible"]["tree"]["rule"]
    elif policy == "zero":
        rule = zero_rule
    else:
        raise ValueError(policy)
    assert rule in RULES
    suffix = finish(inputs.view, contract, rule, paid, lookup)
    return rule, prefix_keys, prefix_values, list(features), suffix


def all_menus(inputs, banks):
    return [{c: {d: menu(x, bank, c, d) for d in DEPTHS} for c in CONTRACTS}
            for x, bank in zip(inputs, banks, strict=True)]


def fit_fold(db, training):
    train_dbs = sorted({name for name, _ in training})
    assert len(train_dbs) == 19 and db not in train_dbs
    fold = dict(training_databases=train_dbs, train_questions=len(training), parameters=PARAMETERS)
    for c in CONTRACTS:
        fold[c] = {}
        for d in DEPTHS:
            survivors = []
            for name, training_menus in training:
                entry = training_menus[c][d]
                if entry["prefix_slot"] is None:
                    costs = tuple(len(entry["menu"][rule]["path"]) for rule in TIE_ORDER[c])
                    survivors.append(Case(name, tuple(entry["features"]), costs))
            fold[c][str(d)] = {mode: fitted_tree(survivors, c, mode) for mode in ("visible", "masked")}
            if d == 0:
                assert fold[c]["0"]["visible"] == fold[c]["0"]["masked"]
    return fold
