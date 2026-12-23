"""Evaluate the released equality classes of the BIRD database copies."""

from collections import defaultdict
from itertools import combinations

from .common import read
from .sampling import summarize

FAMILIES = ("deletion", "repeat", "record", "tie", "update", "missing")
INSERTS = ("repeat", "record", "tie")
UNIONS = {"inserts": INSERTS, "all_new": FAMILIES[1:]}
LABELS = ("typed", "bag", "ex")


def cells():
    """Statement labels by question and image. Each image uses local equality labels."""
    out = defaultdict(lambda: defaultdict(dict))
    for r in read("reuse/bird_deletion.csv.gz"):
        family = "deletion_original" if r["copy"] == "-1" else "deletion"
        out[int(r["qid"])][family, int(r["copy"])][int(r["id"])] = r
    for r in read("reuse/bird_changes.csv.gz"):
        out[int(r["qid"])][r["family"], int(r["copy"])][int(r["id"])] = r
    return out


def outcome(images, a, b, family, scorable):
    """One pair in one family, over all five copies."""
    # Each study labels its copies against its own run on the original database.
    base = (
        images.get(("deletion_original", -1), {}) if family == "deletion" else images["original", 0]
    )
    copies = [images.get((family, i), {}) for i in range(5)]
    found = [[w.get(k) for k in (a, b, -1)] for w in copies]
    ok = lambda r: r is not None and r["state"] == "ok"
    if not (a in base and b in base):
        return dict(complete=0)
    # A pair needs both statements to finish on the original and on every copy.
    if not all(ok(w[0]) and ok(w[1]) for w in [(base[a], base[b]), *found]):
        return dict(complete=0)
    assert base[a]["typed"] == base[b]["typed"]
    r = dict(complete=1, **{k: int(any(w[0][k] != w[1][k] for w in found)) for k in LABELS})
    scored = scorable and ok(base[-1]) and all(ok(w[2]) for w in found)
    start = scored and base[a]["ex"] == base[-1]["ex"]
    keeps = (
        [all(w[i]["ex"] == w[2]["ex"] for w in found) for i in (0, 1)] if start else [None, None]
    )
    r.update(
        moves=int(scored and any(int(w[2]["ref_change"]) for w in found)),
        scored=int(scored),
        start=int(start),
        preview_only=int(start and keeps[0] and not keeps[1]),
        final_only=int(start and keeps[1] and not keeps[0]),
        both=int(start and all(keeps)),
        neither=int(start and not any(keeps)),
        limit=int(base[-1]["limited"]),
    )
    return r


def merge(parts):
    """A union needs every family to be complete."""
    if not all(p["complete"] for p in parts):
        return dict(complete=0)
    r = dict(complete=1, **{k: max(p[k] for p in parts) for k in (*LABELS, "moves")})
    scored = min(p["scored"] for p in parts)
    start = scored and parts[0]["start"]
    a = start and all(p["both"] or p["preview_only"] for p in parts)
    b = start and all(p["both"] or p["final_only"] for p in parts)
    r.update(
        scored=scored,
        start=int(start),
        both=int(a and b),
        preview_only=int(a and not b),
        final_only=int(b and not a),
        neither=int(start and not a and not b),
        limit=parts[0]["limit"],
    )
    return r


EMPTY = dict.fromkeys(
    (*LABELS, "moves", "scored", "start", "both", "preview_only", "final_only", "neither", "limit"),
    0,
)


def evaluate(images, a, b, scorable=True):
    out = {f: outcome(images, a, b, f, scorable) for f in FAMILIES}
    for name, members in UNIONS.items():
        out[name] = merge([out[f] for f in members])
    return {k: {**EMPTY, **v} for k, v in out.items()}


def estimate(items, selector, run, correct=True):
    """Paired intervals. Differences use pairs complete in both families."""
    keys = (*FAMILIES, *UNIONS)
    calc = []
    for k in keys:
        calc += [
            (
                f"{k}:{f}",
                lambda r, k=k, f=f: r["families"][k][f],
                lambda r, k=k: r["families"][k]["complete"],
                100,
            )
            for f in LABELS
        ]
        if correct:
            calc.append(
                (
                    f"{k}:final_minus_preview",
                    lambda r, k=k: (
                        r["families"][k]["final_only"] - r["families"][k]["preview_only"]
                    ),
                    lambda r, k=k: r["families"][k]["start"],
                    100,
                )
            )
        if k != "deletion":
            both = lambda r, k=k: (
                r["families"][k]["complete"] * r["families"]["deletion"]["complete"]
            )
            calc += [
                (
                    f"{k}-deletion:{f}",
                    lambda r, k=k, f=f, both=both: (
                        both(r) * (r["families"][k][f] - r["families"]["deletion"][f])
                    ),
                    both,
                    100,
                )
                for f in LABELS
            ]
    return [
        dict(
            selector=selector,
            run=run,
            **{k: v if isinstance(v, (str, int)) else f"{v:.4f}" for k, v in z.items()},
        )
        for z in summarize(items, f"perturb:{selector}:{run}", calc)
    ]


def all_pairs(seen, db):
    keys = (*FAMILIES, *UNIONS)
    wide = []
    for q, images in sorted(seen.items()):
        if ("deletion_original", -1) not in images:
            continue
        base = images["original", 0]
        ids = sorted(k for k in images["deletion_original", -1] if k >= 0)
        found = defaultdict(list)
        for a, b in combinations(ids, 2):
            if (base[a]["state"], base[b]["state"]) != ("ok", "ok") or base[a]["typed"] != base[b][
                "typed"
            ]:
                continue
            e = evaluate(images, a, b, q != 701)
            for k, v in e.items():
                if v["complete"]:
                    found[k].append(v)
        if found:
            wide.append(
                dict(
                    db=db[q],
                    qid=q,
                    families={
                        k: {
                            **EMPTY,
                            "complete": int(bool(found[k])),
                            **{
                                f: max((v[f] for v in found[k]), default=0)
                                for f in (*LABELS, "moves", "scored")
                            },
                        }
                        for k in keys
                    },
                )
            )
    return wide
