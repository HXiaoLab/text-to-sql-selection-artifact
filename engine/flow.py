"""Independent baseball-elimination check on the recorded tournament states.

For the flow construction see Schwartz (1966), doi:10.1137/1008062, and
Aziz et al. (2015), doi:10.1613/jair.4856. A lower index wins a points tie.
This cross-check runs during offline replay only, outside the service clock.
"""

from collections import deque
from functools import lru_cache


def _can_win(t, wins, pending):
    # Give the target every remaining incident win. Residual games each
    # allocate one indivisible point to exactly one of the two rivals.
    games = [(i, j) for i, j in pending if t != i and t != j]
    target = wins[t] + len(pending) - len(games)
    quota = [target - w - (i < t) for i, w in enumerate(wins)]
    if min(quota) < 0:
        return False
    if not games:
        return True
    n = len(wins)
    src, sink = n + len(games), n + len(games) + 1
    adj = [{} for _ in range(sink + 1)]

    def arc(a, b, cap):
        adj[a][b] = cap
        adj[b][a] = 0

    for h, (i, j) in enumerate(games, start=n):
        arc(src, h, 1)
        arc(h, i, 1)
        arc(h, j, 1)
    for i, cap in enumerate(quota):
        if i != t:
            arc(i, sink, cap)

    # Every augmenting path has a unit bottleneck at its first edge.
    for _ in games:
        parent = {src: None}
        queue = deque([src])
        while queue and sink not in parent:
            u = queue.popleft()
            for v, cap in adj[u].items():
                if cap and v not in parent:
                    parent[v] = u
                    queue.append(v)
        if sink not in parent:
            return False
        v = sink
        while v != src:
            u = parent[v]
            adj[u][v] -= 1
            adj[v][u] += 1
            v = u
    return True


@lru_cache(maxsize=50000)
def possible_by_flow(wins, pending):
    return tuple(t for t in range(len(wins)) if _can_win(t, wins, pending))
