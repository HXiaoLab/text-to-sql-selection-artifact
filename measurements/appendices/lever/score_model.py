"""Fitted three-bin score law, with one shared latent type per request."""
from collections import Counter, defaultdict
from statistics import median
import replay as historical

def category(value):
    if value >= -0.1:
        return 0
    return 1 if value >= -2 else 2

class Pool:
    """Visible view only. Scalar tape values stay outside the planner."""
    def __init__(self, q):
        view = historical.Visible(q)
        self.priors = view.prior
        self.labels = view.labels
        best = {k:max(indices, key=lambda j:(self.priors[j], -j))
                for k,indices in view.members.items()}
        self.keys = sorted(best, key=lambda k:(-self.priors[best[k]], best[k]))
        self.members = [view.members[k] for k in self.keys]
        reps = [best[k] for k in self.keys]
        group_sizes = Counter(view.labels['G'][j] for j in reps)
        self.features = []
        for rank,j in enumerate(reps):
            label = view.labels['G'][j]
            bucket = 0 if rank == 0 else (1 if rank < 4 else 2)
            self.features.append((bucket, int(label[0]=='text'), int(group_sizes[label]>1)))

    def observation(self, rank, logyes):
        return max((historical.f32(self.priors[j] + logyes), -j) for j in self.members[rank])

def bank(q, pool):
    return tuple(q['slots'][members[0]]['logyes'] for members in pool.members)

class Model:
    def __init__(self, training):
        samples = [[], [], []]
        type_counts = [0, 0]
        pools = [[1]*3 for _ in range(2)]
        cells = defaultdict(lambda:[0]*3)
        for pool,values in training:
            cats = [category(v) for v in values]
            h = int(2 * sum(c != 0 for c in cats) >= len(cats))
            type_counts[h] += 1
            for x,c,f in zip(values,cats,pool.features,strict=True):
                samples[c].append(x)
                pools[h][c] += 1
                cells[h,f][c] += 1
        self.hard = (1+type_counts[1]) / (2+sum(type_counts))
        self.support = [historical.f32(median(xs) if xs else default)
                        for xs,default in zip(samples,(-0.01,-0.5,-4))]
        self.laws = {}
        for bucket in range(3):
            for opaque in range(2):
                for shared in range(2):
                    f = (bucket,opaque,shared)
                    laws = []
                    for h in (0,1):
                        obs = cells[h,f]
                        laws.append(tuple((v + 6*p/sum(pools[h]))/(sum(obs)+6)
                                          for v,p in zip(obs,pools[h])))
                    self.laws[f] = tuple(laws)
        self.record = dict(hard=self.hard,support=self.support,type_counts=type_counts,
                           keys=sum(map(len,samples)), type_pooled_add1=pools,
                           feature_laws={str(f):v for f,v in self.laws.items()},
                           feature_bin_counts={str(k):v for k,v in cells.items()})

def prediction(laws, belief, c):
    # Keep both components to preserve small positive weights through long runs.
    easy,hard = belief[0]*laws[0][c],belief[1]*laws[1][c]
    mass = easy+hard
    return mass, (easy/mass,hard/mass)
