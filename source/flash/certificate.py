"""Bounds on complete native (score, votes, -first_slot) keys over [0,1]."""
from itertools import combinations

def key(g,p):
    return (g['votes']*p,g['votes'],-g['slot'])

def certain(groups,known):
    """An unscored group can itself be certified if it wins even at zero."""
    lowers=[key(g, known.get(i,0.0)) for i,g in enumerate(groups)]
    uppers=[key(g, known.get(i,1.0)) for i,g in enumerate(groups)]
    for i,lower in enumerate(lowers):
        if all(i==j or lower>=upper for j,upper in enumerate(uppers)):
            return i
    return None

def sequence(groups,order):
    known={}
    trace=[]
    if not groups: return 0,trace
    winner=certain(groups,known)
    for i in order:
        if winner is not None: break
        known[i]=groups[i]['p_yes'];trace.append(i)
        winner=certain(groups,known)
    assert winner is not None
    return groups[winner]['slot'],trace

def descending(groups):
    return sorted(range(len(groups)),key=lambda i:(-groups[i]['votes'],groups[i]['slot']))

def minimum(groups):
    if not groups: return 0
    for count in range(len(groups)+1):
        for subset in combinations(range(len(groups)),count):
            known={i:groups[i]['p_yes'] for i in subset}
            if certain(groups,known) is not None: return count
    raise AssertionError
