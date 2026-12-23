"""Replay the original bootstrap counts where seeded NumPy streams diverged.

A block is identified only by the random stream position, ordered integer
frequencies and number of draws. It has no estimates or question labels.
All other blocks are drawn directly with NumPy.
"""

import json
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parents[1] / "data" / "timing"


def key(state, frequencies, size):
    args = [state, frequencies, size]
    return sha256(json.dumps(args, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@lru_cache(maxsize=1)
def blocks():
    return json.loads((DATA / "blocks.json").read_text())


def digest(a):
    return sha256(a.astype("<i8", copy=False).tobytes()).hexdigest()


def recorded(k, record):
    with np.load(DATA / "counts.npz", allow_pickle=False) as file:
        a = file[k].T.astype(np.int64, order="C")
    assert k == key(record["initial"], record["freq"], record["draws"])
    assert a.shape == (record["draws"], len(record["freq"]))
    assert (a >= 0).all() and (a.sum(axis=1) == sum(record["freq"])).all()
    assert digest(a) == record["sha256"]
    return a


def multinomial(rng, frequencies, size):
    n = int(frequencies.sum())
    state = rng.bit_generator.state
    k = key(state, frequencies.tolist(), size)
    record = blocks().get(k)
    if record is None:
        return rng.multinomial(n, frequencies / n, size)
    a = recorded(k, record)
    # Continue the same stream for the remaining strata and database draws.
    rng.bit_generator.state = record["after"]
    return a


DRAWS = 10_000


def random_state(tag):
    return np.random.default_rng(
        int.from_bytes(sha256(("rg20-v1:" + tag).encode()).digest()[:8], "big")
    )


def weights(tag, db, data):
    """Bootstrap by question within each database and by whole database.
    Identical rows are combined only to accelerate draws from the empirical law.
    """
    g = np.unique(np.asarray(db), return_inverse=True)[1].reshape(-1)
    x = np.asarray(data, dtype=np.float64)
    assert len(g) == len(x) > 0 and x.ndim == 2 and np.isfinite(x).all()
    a = np.zeros((DRAWS, x.shape[1]))
    groups = []
    rng = random_state(tag)
    for k in range(int(g.max()) + 1):
        t = x[g == k]
        groups.append(t.sum(axis=0))
        unique, freq = np.unique(t, axis=0, return_counts=True)
        if len(freq) == 1:
            a += t.sum(axis=0)
        else:
            a += multinomial(rng, freq, DRAWS) @ unique
    d = len(groups)
    return a, multinomial(rng, np.ones(d, dtype=np.int64), DRAWS) @ np.asarray(groups)


def ci(values, prefix=""):
    z = values[np.isfinite(values)]
    lo, hi = np.percentile(z, [2.5, 97.5]) if len(z) else ("", "")
    return {prefix + "lo": lo, prefix + "hi": hi, prefix + "draws": len(z)}


def rate(tag, db, cols, ratios):
    """Ratios map labels to numerator, denominator, and reporting scale."""
    assert len(db) == len(next(iter(cols.values())))
    labels = list(cols)
    data = np.array([cols[k] for k in labels], dtype=np.float64).T
    tot = data.sum(axis=0)
    a, b = weights(tag, db, data)
    out = []
    for name, (u, v, s) in ratios.items():
        i, j = labels.index(u), labels.index(v)
        f, g = tot[i], tot[j]
        with np.errstate(divide="ignore", invalid="ignore"):
            z = ci(s * a[:, i] / a[:, j])
            z.update(ci(s * b[:, i] / b[:, j], "db_"))
        out.append(
            dict(
                metric=name,
                n=len(db),
                databases=len(set(db)),
                num=f,
                den=g,
                value=s * f / g if g else "",
                **z,
            )
        )
    return out


def summarize(items, tag, calc):
    """Each tuple is (label, numerator(row), denominator(row), scale)."""
    data = {}
    ratios = {}
    for key, f, d, s in calc:
        data[key] = [f(r) for r in items]
        data["n_" + key] = [d(r) for r in items]
        ratios[key] = (key, "n_" + key, s)
    return rate(tag, [r["db"] for r in items], data, ratios)
