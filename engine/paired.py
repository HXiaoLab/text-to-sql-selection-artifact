"""Matched p99 perturbations and independent 14B Full comparisons on archived requests."""

from itertools import combinations, product

import numpy as np
import pandas as pd
from files import writecsv

REPS = 10000


def resample(delta_a, delta_b, ids, width, rng):
    """Use the same indices on both arms. The rows of each matrix are whole clusters."""
    assert delta_a.shape == delta_b.shape and ids.size == delta_a.shape[0]
    assert len(np.unique(ids)) == len(ids) and ids.size % width == 0
    a, b = delta_a.to_numpy(), delta_b.to_numpy()
    # In the question resampling, the question rows are sorted by database.
    # Each group of 'width' rows defines one sampling stratum.
    values = []
    for start in range(0, REPS, 200):
        count = min(200, REPS - start)
        draws = rng.integers(0, width, size=(count, len(ids)))
        idx = draws + (np.arange(len(ids)) // width * width)

        def p99(data, idx=idx, count=count):
            return np.quantile(data[idx].reshape(count, -1), 0.99, axis=1, method="linear")

        values.extend(p99(b) - p99(a))
    return np.quantile(values, [0.025, 0.975], method="linear")


def tails(root):
    raw = pd.concat(
        [pd.read_csv(root / f"ledgers/live-q{m}/questions.csv") for m in [7, 14, 32]],
        ignore_index=True,
    )
    rows = []
    keys = ["model", "mode", "load", "qps"]
    for (model, mode, load, rate), v in raw.groupby(keys):

        def timings(arm, v=v):
            x = (
                v[v.arm == arm]
                .pivot(index=["db", "qid"], columns="round", values="latency_ms")
                .sort_index()
            )
            assert x.shape == (132, 9) and not x.isna().any().any()
            assert np.all(x.groupby(level="db").size().values == 12)
            assert list(x.columns) == list(range(1, 10))
            return x

        a, b = timings("loss-G"), timings("cross_loss-G")
        assert a.index.equals(b.index)
        # Reuse identical question strata in all settings. Runs remain separate.
        qlo, qhi = resample(
            a, b, a.index.get_level_values("qid").values, 12, np.random.default_rng(161201)
        )
        rlo, rhi = resample(a.T, b.T, a.columns.values, 9, np.random.default_rng(161202))
        p, q = [np.quantile(x.to_numpy(), 0.99, method="linear") for x in (a, b)]
        rows.append(
            dict(
                model=model,
                k=2 if mode == "dual" else 1,
                load=load,
                rate=rate,
                questions=len(a),
                rounds=a.shape[1],
                requests=a.size,
                resamples=REPS,
                loss_ms=p,
                priority_ms=q,
                difference_ms=q - p,
                question_low=qlo,
                question_high=qhi,
                round_low=rlo,
                round_high=rhi,
            )
        )
    result = pd.DataFrame(rows).sort_values(["model", "k", "rate"])
    assert len(result) == 8
    result.to_csv(root / "diagnostics/p99-paired.csv", index=False, float_format="%.8f")


def drift(root):
    x = pd.read_csv(root / "ledgers/repeat/questions.csv")
    assert set(x.session) == {1, 2}
    rows = []
    for mode, v in x.groupby("mode"):
        blocks = {}
        for (session, rnd, arm), block in v.groupby(["session", "round", "arm"]):
            z = block.sort_values("question")
            assert len(z) == z.question.nunique() == 132
            blocks[session, rnd, arm] = z[["question", "selected", "group"]].to_numpy()

        def compare(which, pairs, blocks=blocks, mode=mode):
            sql = group = total = 0
            for u, w in pairs:
                a, b = blocks[u], blocks[w]
                assert np.array_equal(a[:, 0], b[:, 0])
                sql += int((a[:, 1] != b[:, 1]).sum())
                group += int((a[:, 2] != b[:, 2]).sum())
                total += len(a)
            rows.append(
                dict(
                    mode=mode,
                    pairing=which,
                    questions=132,
                    pairs=total,
                    sql_changes=sql,
                    group_changes=group,
                    sql_rate_pct=round(100 * sql / total, 7),
                    group_rate_pct=round(100 * group / total, 7),
                )
            )

        rounds = range(1, 9)
        for sess in [1, 2]:
            compare(
                f"within_{sess}",
                (((sess, i, "full"), (sess, j, "full")) for i, j in combinations(rounds, 2)),
            )
        compare(
            "within",
            (((s, i, "full"), (s, j, "full")) for s in [1, 2] for i, j in combinations(rounds, 2)),
        )
        compare("between", (((1, i, "full"), (2, j, "full")) for i, j in product(rounds, repeat=2)))
        compare(
            "same_round_R",
            (
                ((s, i, a), (s, i, "full"))
                for s, i, a in product([1, 2], rounds, ["source-R", "cross-R"])
            ),
        )
    writecsv(root / "diagnostics/processes.csv", rows)


def build(root):
    tails(root)
    drift(root)
