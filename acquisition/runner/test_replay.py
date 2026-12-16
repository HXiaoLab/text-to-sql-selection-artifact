"""Offline checks. Use --references PATH for the earlier 132-list frozen totals."""
import argparse
import gzip
import itertools
import json
from pathlib import Path
from random import Random

import replay
from panel import Question, edges, load_panel
from possible import feasible


def fixture(labels, first5=None):
    n = len(labels)
    q = Question(42, "fixture", [str(i) for i in range(n)], labels,
                 [dict(i=i, j=j) for i, j in edges(n)])
    q.old = False
    q.first5 = first5 or min(5, n)
    return q


def brute(n, scores, pending):
    result = set()
    for outcome in itertools.product(*pending):
        total = list(scores)
        for w in outcome:
            total[w] += 1
        result.add(total.index(max(total)))
    return tuple(sorted(result))


def check_tables():
    rng = Random(11212)
    for n, width in itertools.product(range(1, 6), (1, 2)):
        table, powers = replay._small(n, width)
        cases = range(len(table)) if n <= 3 else rng.sample(range(len(table)), 64)
        for state in cases:
            pending = []
            scores = [0] * n
            for (i, j), pw in zip(edges(n), powers, strict=True):
                v = state // pw % (width + 2)
                if v == width + 1:
                    pending += [(i, j)] * width
                else:
                    scores[i] += v
                    scores[j] += width - v
            expected = feasible(n, scores, pending)
            if len(pending) <= 8:
                assert expected == brute(n, scores, pending)
            assert table[state] == sum(1 << x for x in expected)


def check_large():
    # Draws can include duplicates. The first five draws yield four distinct SQL.
    q = fixture([0, 0, 2, 3, 2, 0, 2], first5=4)
    rng = Random(212)
    wins = [rng.choices(pair, k=2) for pair in edges(7)]
    prefix = fixture(q.labels[:4])
    prefix_wins = [p for edge, p in zip(edges(7), wins, strict=True) if edge[1] < 4]
    five = replay.analyze(q, wins, 5)
    assert five == replay.analyze(prefix, prefix_wins, 5)
    eight = replay.analyze(q, wins, 8)
    replay.add_minima(eight, q, wins, 8)
    assert all(r["incompatible"] is None for r in eight)
    for width, row in enumerate(eight, start=1):
        assert row["Full"] == 21 * width
        assert row["stratum"] == "mixed" and row["order_changes"]
        assert row["flips"] == sum(a != b for a, b in wins)
        assert row["group"] == q.labels[row["winner"]]
        assert all(row[x + "_R_winner"] == row["winner"] for x in replay.ORDERS)
        for name in replay.ORDERS:
            assert q.labels[row[name + "_G_winner"]] == row["group"]
    # Eight distinct candidates and split pairs produce an eight-way tie.
    q = fixture(list(range(8)))
    rows = replay.analyze(q, edges(8), 8)
    assert rows[1]["winner"] == 0 and rows[1]["Full"] == 56 and rows[1]["flips"] == 28
    assert rows[1]["direct_Full"] == 56 and not rows[1]["direct_sql_change"]
    for row in rows:
        for name in replay.ORDERS:
            assert row[name + "_R"] == row[name + "_G"]
        assert row["fixed_R_delta"] == row["adaptive_G_delta"] == 0


def check_contracts():
    for labels in ([0], [0, 0], [0, 0, 2], [0, 1, 2], [0, 0, 0]):
        q = fixture(labels)
        n = len(labels)
        for votes in itertools.product(*(itertools.product(edge, repeat=2) for edge in edges(n))):
            rows = replay.analyze(q, votes, 5)
            replay.add_minima(rows, q, votes, 5)
            for width, row in enumerate(rows, start=1):
                score = [sum(pair[:width].count(i) for pair in votes) for i in range(n)]
                assert row["winner"] == score.index(max(score))
                assert row["min_G"] <= row["min_R"] <= row["Full"]
                assert row["G_mask"].bit_count() * width == row["min_G"]
                assert row["R_mask"].bit_count() * width == row["min_R"]
                if not row["incompatible"]:
                    assert row["G_mask"] & row["R_mask"] == row["G_mask"]
                if len(set(labels)) == 1:
                    assert row["min_G"] == row["source_G"] == 0
                    if width == 2:
                        assert row["direct_Full"] == row["direct_R"] == row["direct_G"] == 0
                        assert row["direct_winner"] == 0
    q = fixture([0, 1, 1])
    good = [(0, 1), (2, 0), (1, 2)]
    for bad in (good[:-1], good + [good[0]], [(2, 1), *good[1:]], [(0,), *good[1:]]):
        try:
            replay.analyze(q, bad, 5)
        except ValueError:
            pass
        else:
            raise AssertionError("malformed matrix accepted")
    rows = replay.analyze(q, good, 5)
    try:
        replay.summarize(rows + rows)
    except ValueError:
        pass
    else:
        raise AssertionError("double counting allowed")


def frozen(path):
    """Tables 5 and 6, swap counts, direct credit and subset intersections."""
    references = json.loads(gzip.decompress(path.read_bytes()))
    # calls in source, cross, fewest losses, cross + fewest losses, then
    # min_R, min_G, opposite, incompatible, intersection, flips, direct fields.
    expected = {
        ("7", "single"): (882, 657, 928, 619, 698, 553, 798, 533, 523, 383, 14, 5, 1, 601),
        ("14", "single"): (871, 651, 918, 609, 652, 511, 768, 492, 494, 362, 14, 12, 2, 443),
        ("32", "single"): (878, 628, 917, 567, 664, 512, 793, 471, 506, 361, 14, 15, 4, 444),
        ("7", "dual"): (1906, 1486, 1990, 1364, 1596, 1276, 1778, 1172, 1416, 1020, 12, 9, 3,
                          601, 1568, 1260, 1234, 20, 2),
        ("14", "dual"): (1824, 1380, 1958, 1286, 1426, 1102, 1680, 1060, 1228, 838, 19, 13, 7,
                           443, 1568, 1174, 1168, 19, 4),
        ("32", "dual"): (1844, 1358, 1942, 1228, 1446, 1096, 1692, 990, 1270, 836, 17, 16, 6,
                           444, 1568, 1136, 1124, 22, 2),
    }
    panel = load_panel()
    for model, ref in references.items():
        rows = []
        for q in panel:
            q.old, q.first5 = True, len(q.texts)
            votes = list(zip(ref["canonical"][str(q.qid)], ref["reverse"][str(q.qid)], strict=True))
            records = replay.analyze(q, votes, 5)
            replay.add_minima(records, q, votes, 5)
            rows.extend(records)
        for row in replay.summarize(rows):
            if row["cohort"] != "all" or row["stratum"] != "all":
                continue
            mode = row["prompts"]
            assert row["questions"] == row["min_questions"] == 132 and row["databases"] == 11
            assert row["order_changes"] == 61
            assert row["fixed_R_omit_min"] > 0 > row["fixed_G_omit_max"]
            assert row["adaptive_R_omit_min"] > 0 > row["adaptive_G_omit_max"]
            keys = replay.CALLS + ("min_R", "min_G", "opposite", "incompatible", "intersection", "flips")
            if mode == "dual":
                keys += replay.DIRECT
            assert tuple(row[k] for k in keys) == expected.pop((model, mode))
    assert not expected
    print("旧 132 题、六组冻结记录复算一致。")


def selfcheck():
    if not __debug__:
        raise ValueError("测试需要开启 Python 断言")
    check_tables()
    check_contracts()
    check_large()
    print("矩阵回放、首五抽、八候选、证书与最少比较次数合成测试通过。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--references", type=Path)
    args = parser.parse_args()
    selfcheck()
    if args.references:
        frozen(args.references)
