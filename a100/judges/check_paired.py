"""Small counterexamples for malformed records, ties, and early stopping."""
from paired_replay import check, vector


def example():
    # Arrival order is not call order. The third candidate wins.
    row = [0, 0, 0, 0, 3, 2, 0, [[1, 2], [0, 0], [2, 2]]]
    calls, winner = vector(3, 1, row)
    assert calls == (0, 2, 2) and winner == 2
    for order in ('source', 'cross'):
        stops = check([0, 0, 0], 1, order, calls)
        assert stops['G'] == (0, 0) and stops['R'][1] == 2
        assert check([0], 2, order, ()) == {'R': (0, 0), 'G': (0, 0)}
        assert check([0, 1], 2, order, (1, 0))['R'] == (2, 0)
    for bad in ([[1, 2], [1, 2], [2, 2]], [[0, 2], [1, 2], [2, 2]],
                [[1, 2], [0, 0]], [[1, 2], [0, 0], [3, 2]]):
        try:
            vector(3, 1, row[:7] + [bad])
        except ValueError:
            continue
        raise AssertionError("Accepted an inconsistent Full record")
    print("Verified reordered calls, ties, entry stops and malformed records.")


if __name__ == '__main__':
    example()
