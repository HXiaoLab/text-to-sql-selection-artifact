"""Compact projections of the two signed study ledgers. Every value is numeric."""
RULE_NAMES = ("prior", "source", "G-challenger", "R-challenger", "G-minority", "R-minority")


def model_record(contract, bound_keys):
    # Both experiments now use the key numbers on the public tape, local to the question.
    def ids(ranks):
        return [bound_keys[rank] for rank in ranks]

    paths = [[ids(contract[arm]["path"]), contract[arm]["slot"]]
             for arm in ("fixed", "adaptive")]
    return [ids(contract["preorder"]), *paths]


def probe_record(entry):
    rule = entry["choice"]["visible"]
    prefix = entry["probe"]
    if rule is None:
        return [len(prefix), -1, prefix, entry["prefix_slot"]]
    route = entry["menu"][rule]
    return [len(prefix), RULE_NAMES.index(rule), prefix + route["path"], route["slot"]]
