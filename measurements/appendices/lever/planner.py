"""Exhaustive within-block fixed and adaptive planning over a discrete score forecast."""
from collections import defaultdict
from functools import cache
from itertools import permutations
import math
import replay as historical
from score_model import category, prediction

EMPTY = (-math.inf, -100000)
TOL = 1e-12

def argmin(items):
    minimum = min(val for val,key in items)
    return min(key for val,key in items if val <= minimum+TOL)

class Planner:
    def __init__(self,pool,model,contract):
        self.pool = pool
        self.labels = pool.labels[contract]
        self.model = model
        self.laws = [model.laws[f] for f in pool.features]
        self.predicted = [[pool.observation(k,v) for v in model.support] for k in range(len(pool.keys))]
        self.blocks = [tuple(range(b,min(b+4,len(pool.keys)))) for b in range(0,len(pool.keys),4)]
        self.bounds = []
        for members in pool.members:
            top = max(pool.priors[j] for j in members)
            earlier = -math.inf
            candidates = []
            for j in members:
                u = pool.priors[j]
                if u > earlier:
                    candidates.append((u, -j))
                earlier = max(earlier, u)
            self.bounds.append((top,candidates))
        self.state = cache(self._state)

    def _state(self,mask,best):
        viable = [] if not mask else [-best[1]]
        live_keys = []
        for k,(top,candidates) in enumerate(self.bounds):
            if mask & (1 << k) or top < best[0]:
                continue
            eps = historical.twice_ulp(max(abs(best[0]),abs(top))) if mask else math.inf
            live = [-neg_j for u,neg_j in candidates if (u,neg_j)>best and top-u<=eps]
            if live:
                viable.extend(live)
                live_keys.append(k)
        selected = min(viable)
        stopped = all(self.labels[j]==self.labels[selected] for j in viable)
        return stopped, selected, tuple(live_keys)

    def fixed(self):
        # Surviving incumbent probability masses at each purchased subset, per latent type.
        first = tuple({EMPTY:p} for p in (1-self.model.hard,self.model.hard))
        before = 0
        order, expected = [],0.
        for block in self.blocks:
            end = (1<<len(block))-1
            dist, survival = {0:first}, {}
            for subset in range(end+1):
                mask = before | (subset << block[0])
                if subset:
                    pos = (subset & -subset).bit_length()-1
                    k = block[pos]
                    prev = dist[subset ^ (1 << pos)]
                    next_dist = (defaultdict(float),defaultdict(float))
                    for h,old in enumerate(prev):
                        for incumbent,p in old.items():
                            for c,forecast in enumerate(self.predicted[k]):
                                best = max(incumbent,forecast)
                                if not self.state(mask,best)[0]:
                                    next_dist[h][best] += p*self.laws[k][h][c]
                    dist[subset] = next_dist
                elif self.state(0,EMPTY)[0]:
                    dist[0] = ({},{})
                survival[subset] = sum(sum(d.values()) for d in dist[subset])
            costs = []
            for perm in permutations(block):
                subset,cost = 0,0.
                for k in perm:
                    cost += survival[subset]
                    subset |= 1 << (k-block[0])
                costs.append((cost,perm))
            choice = argmin(costs)
            expected += next(val for val,perm in costs if perm == choice)
            order.extend(choice)
            before |= end << block[0]
            first = dist[end]
        return order,expected

    def adaptive_choice(self,mask,best,belief):
        block = self.blocks[mask.bit_count()//4]
        def solve(m,w,h):
            remaining = [k for k in block if not m & (1<<k)]
            if not remaining or self.state(m,w)[0]:
                return 0.,None
            if len(remaining)==1:
                return 1.,remaining[0]
            choices = []
            for k in remaining:
                cost = 1.
                for c,future in enumerate(self.predicted[k]):
                    mass,posterior = prediction(self.laws[k],h,c)
                    continuation,_ = solve(m | (1<<k),max(w,future),posterior)
                    cost += mass*continuation
                choices.append((cost,k))
            choice = argmin(choices)
            return next(cost for cost,k in choices if k==choice),choice
        return solve(mask,best,belief)[1]

    def run(self,order,purchase,arm):
        initial = (1-self.model.hard,self.model.hard)
        mask,best,belief = 0,EMPTY,initial
        path,opportunities,forks = [],[],[]
        while True:
            stopped,output,viable = self.state(mask,best)
            if stopped:
                return dict(path=path,slot=output,opportunities=opportunities,forks=forks)
            if path and arm=='adaptive':
                block = self.blocks[len(path)//4]
                choices = [k for k in block if not mask & (1<<k)]
                opportunities.append([len(viable),len(set(choices).intersection(viable)),len(choices)])
            if not path or arm=='fixed':
                k = order[len(path)]
            else:
                planning_belief = initial if arm=='reset' else belief
                k = self.adaptive_choice(mask,best,planning_belief)
            assert k is not None and not mask & (1<<k)
            new_mask = mask | (1<<k)
            if arm=='adaptive':
                alternatives = []
                for c,future in enumerate(self.predicted[k]):
                    _,posterior = prediction(self.laws[k],belief,c)
                    simulated = max(best,future)
                    alternative = None if self.state(new_mask,simulated)[0] else self.adaptive_choice(new_mask,simulated,posterior)
                    alternatives.append(alternative)
                if len(set(alternatives))>1:
                    forks.append([len(path),alternatives])
            value = purchase(k)
            _,belief = prediction(self.laws[k],belief,category(value))
            mask,best = new_mask,max(best,self.pool.observation(k,value))
            path.append(k)
