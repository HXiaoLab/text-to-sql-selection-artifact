"""Hindsight subset certificates, counts and honest bounds in the finite paid-prompt bank."""
from collections import Counter
from itertools import combinations
from pathlib import Path
import argparse
from .groups import entries,exact,firsts,leaves
def answer(slot):
    return (slot['group'], slot['full']) if slot['complete'] else (None,None)

def subsets(keys,k):return combinations(keys,k)
def frontier(points):
    return sorted([list(p) for p in points if not any(y!=p and y[0]<=p[0] and y[1]<=p[1] for y in points)])
def solve(q):
    slots=q['slots'];weights=firsts([s['sha'] for s in slots])
    scores={g['slot']:g['p_yes'] for g in q['groups'] if g['p_yes'] is not None}
    result={'source':q['source'],'qid':q['qid'],'db':q['db'],'distinct':len(weights)}
    if len(weights)>8:return result | {'status':'width-cap'}
    possible={g:set() for g in ('R','G')}
    skipped=set();counts=Counter()
    for nx in range(len(weights)+1):
        for visited in subsets(weights,nx):
            seen={i:answer(slots[i]) for i in visited}
            remain={i:w for i,w in weights.items() if i not in seen}
            # Bank only contains actual native final representative inputs. A paid score
            # remains bound to its own text when changed by a hypothetical completion.
            available=list(set(visited)&scores.keys())
            for nv in range(len(available)+1):
                pair=(nx,nv)
                if all(any(x<=nx and v<=nv for x,v in possible[g]) for g in possible):continue
                if leaves(len(remain),len(entries(seen,weights)))>600:
                    skipped.add(pair);counts['cap']+=1;continue
                for paid in subsets(available,nv):
                    known={i:scores[i] for i in paid}
                    counts['histories']+=1
                    for g in possible:
                        if pair in possible[g]:continue
                        got,ok=exact(weights,seen,remain,known,g)
                        assert ok
                        if got is not None:possible[g].add(pair)
                    if all(pair in possible[g] for g in possible):break
    if len(weights)==1:
        assert possible['G']==possible['R']=={(0,0)}
    res=result | {'status':'bounded','counts':dict(counts)}
    for g in possible:
        res[g]=frontier(possible[g])
        res['unruled_'+g]=frontier({p for p in skipped if not any(x<=p[0] and v<=p[1] for x,v in possible[g])})
    return res
