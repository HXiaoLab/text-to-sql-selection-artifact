"""Cost-sensitive tree with the frozen thresholds, split support and tie rules."""
import math
from collections import Counter
from dataclasses import dataclass

FEATURES = (
    "slots", "keys", "R_labels", "G_labels", "opaque_slots", "top_source_position",
    "keys_per_slot", "G_per_R", "top_G_rep_fraction", "top_R_rep_fraction",
    "top_second_prior_gap", "top_other_G_prior_gap", "top_other_R_prior_gap",
    "first_logyes", "second_logyes", "viable_keys", "viable_labels", "incumbent_label_fraction",
)
COUNT = (1, 2, 4, 8, 16)
FRACTION = (.25, .5, .75)
GAP = (0, .1, .5, 2)
LOGYES = (-2, -.1)
THRESHOLDS = (COUNT,) * 6 + (FRACTION,) * 4 + (GAP,) * 3 + (LOGYES, LOGYES, COUNT, COUNT, FRACTION)
PARAMETERS = dict(feature_names=FEATURES, thresholds=THRESHOLDS, max_depth=3, min_child_n=16,
                  min_child_dbs=3, min_gain=3)
TIE_ORDER = {
    "G": ("G-challenger", "prior", "source", "R-challenger", "G-minority", "R-minority"),
    "R": ("prior", "G-challenger", "source", "R-challenger", "G-minority", "R-minority"),
}


def mask_paid(features):
    return features[:13] + (math.inf,) * 5


@dataclass(frozen=True)
class Case:
    db: str
    features: tuple
    costs: tuple  # suffix lengths in contract-specific tie order


def fitted_tree(cases, contract, visibility):
    """Fit exclusively on training survivors. Pre-lock exits have zero suffix for every rule."""
    rules = TIE_ORDER[contract]
    if visibility == "masked":
        cases = [Case(c.db, mask_paid(c.features), c.costs) for c in cases]

    # Each integer bit set denotes a subset of these training cases. Intersections
    # compute candidate child membership. Cost planes give exact integer totals.
    candidates = []
    for column, thresholds in enumerate(THRESHOLDS):
        for threshold in thresholds:
            selection = sum(1 << i for i, c in enumerate(cases) if c.features[column] <= threshold)
            candidates.append((column, threshold, selection))
    db_sets = {}
    for i, c in enumerate(cases):
        db_sets[c.db] = db_sets.get(c.db, 0) | (1 << i)
    cost_planes = []
    for j in range(len(rules)):
        max_cost = max((case.costs[j] for case in cases), default=0)
        planes = []
        for bit in range(max_cost.bit_length()):
            selected = sum(1 << i for i, c in enumerate(cases) if (c.costs[j] >> bit) & 1)
            planes.append((1 << bit, selected))
        cost_planes.append(planes)

    def sums(members):
        return [sum(weight * (members & plane).bit_count() for weight, plane in planes)
                for planes in cost_planes]

    def grow(members, depth):
        totals = sums(members)
        minimum = min(totals)
        minimizers = [rule for rule, total in zip(rules, totals) if total == minimum]
        db_counts = {db: (members & subset).bit_count() for db, subset in db_sets.items() if members & subset}
        node = dict(n=members.bit_count(), db_counts=db_counts, costs=dict(zip(rules, totals)),
                    minimizers=minimizers, rule=minimizers[0], split=None)
        if depth == PARAMETERS["max_depth"]:
            return node
        best_gain = PARAMETERS["min_gain"] - 1
        best = None
        for column, threshold, selected in candidates:
            left = members & selected
            right = members ^ left
            if min(left.bit_count(), right.bit_count()) < PARAMETERS["min_child_n"]:
                continue
            if any(sum(bool(side & db) for db in db_sets.values()) < PARAMETERS["min_child_dbs"]
                   for side in (left, right)):
                continue
            lcosts = sums(left)
            rcosts = [total - lcost for total, lcost in zip(totals, lcosts)]
            gain = minimum - min(lcosts) - min(rcosts)
            if gain > best_gain:
                best_gain = gain
                best = column, threshold, left, right
        if best is not None:
            column, threshold, left, right = best
            node["split"] = dict(column=column, threshold=threshold, gain=best_gain)
            node["left"] = grow(left, depth + 1)
            node["right"] = grow(right, depth + 1)
        return node

    return dict(training_survivors=len(cases), tie_order=rules, tree=grow((1 << len(cases)) - 1, 0))


def predict(tree, features):
    while (split := tree["split"]) is not None:
        side = "left" if features[split["column"]] <= split["threshold"] else "right"
        tree = tree[side]
    return tree["rule"]
