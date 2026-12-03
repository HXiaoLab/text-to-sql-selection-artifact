"""Independent completion enumeration. Each hypothetical winner may take any
subset of unread keys. The other unread keys fail. Every possible winner of
the unrestricted completion game has a representative in these assignments.
"""
import json,csv,gzip,hashlib,time
from collections import Counter,defaultdict
from pathlib import Path
from itertools import combinations
from functools import lru_cache
import argparse

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--addon', type=Path, required=True, help='Directory with tape, publisher hash lists and expected bills')
parser.add_argument('--output', type=Path, required=True, help='Directory where judge results are written')
args=parser.parse_args()
base=args.addon
dest=args.output
dest.mkdir(parents=True,exist_ok=True)
data=[json.loads(l) for l in gzip.open(base/'tape.jsonl.gz','rt')]
ledger=defaultdict(list)
for b in csv.DictReader(gzip.open(base/'expected/bills.csv.gz','rt')):
    ledger[int(b['q']),b['interface']].append(b)
failed='fail'
fresh='new'
N_masks=0
N_worlds=0
def judge(row,method):
    slots=row['slots']
    full=[r[method] for r in row['u']]
    key_slots=[full[j]['lexical'] for j in slots]
    keys=list(dict.fromkeys(key_slots))
    reps=[slots[key_slots.index(k)] for k in keys]
    view=[full[i] for i in reps]
    shape=[row['u'][i]['shape'] for i in reps]
    weights=[key_slots.count(k) for k in keys]
    n=len(keys)
    ordered=row['ordered']
    dynamic=row['unordered_limit'] or row['clock']
    def bits(mask):
        return [i for i in range(n) if mask & (1<<i)]
    @lru_cache(None)
    def possible(mask):
        global N_masks,N_worlds
        N_masks+=1
        knownids=bits(mask)
        unknown=bits(((1<<n)-1)^mask)
        # Use materialized counts/width on paid keys only. The rest can
        # constrain their hypothetical native result only through static facts.
        group={i:view[i]['native'] for i in knownids if view[i]['native']>=0}
        unique=list(dict.fromkeys(group.values()))
        any_empty=any(view[i]['native_rows']==0 for i in group)
        opts=set()
        for target in [*unique,fresh]:
            accepted=[i for i,k in group.items() if k==target]
            if accepted:
                ref=view[accepted[0]]
                nr=ref['native_rows']
                width=ref['width']
            for subset in range(1<<len(unknown)):
                inc=[key for j,key in enumerate(unknown) if subset & (1<<j)]
                if target==fresh:
                    if any_empty and len({shape[i][0] for i in inc if shape[i][0]})>1:
                        continue
                elif any(nr and shape[i][0] not in (0,width) or nr>1 and shape[i][1] for i in inc):
                    continue
                N_worlds+=1
                assigned={**group,**{i:target for i in inc}}
                if not assigned:
                    opts.add((-1,failed));continue
                counts=Counter()
                for i,v in assigned.items(): counts[v]+=weights[i]
                maxi=max(counts.values())
                priority=min(i for i,v in assigned.items() if counts[v]==maxi)
                opts.add((priority,assigned[priority]))
        if opts=={(-1,failed)}: return True,True
        if (-1,failed) in opts: return False,False
        rr=len({view[i]['form'] for i,t in opts})==1
        if rr or dynamic: return rr,rr
        for i in knownids:
            obs=view[i]
            if not obs['safe'] or obs['native']<0: continue
            allowed=True
            for j,k in opts:
                other=view[j]
                if obs['form']==other['form'] or obs['lexical']==other['lexical']: continue
                if not other['safe']:
                    allowed=False; break
                if mask & (1<<j):
                    if obs['full']!=other['full']:
                        allowed=False;break
                    continue
                if k!=obs['native']:
                    allowed=False;break
                width,at_most_one,unique_rows=shape[j]
                if obs['native_rows']==0:
                    certified=width>0 and width==obs['width']
                else:
                    certified=unique_rows and obs['rows']==obs['native_rows'] and (obs['rows']<=1 or not ordered)
                if not certified:
                    allowed=False;break
            if allowed: return True,False
        return False,False
    for b in ledger[row['id'],method]:
        old={'cold':0,'first':1,'full':(1<<n)-1}[b['cache']]
        order=list(range(n))
        if b['order']=='frequency': order.sort(key=lambda i:(-weights[i],i))
        trace=[i for i in order if not old & (1<<i)]
        target=(int(b['G']),int(b['R']))
        masks=[old]
        for i in trace: masks.append(masks[-1]|1<<i)
        first=[None,None]
        for nread,m in enumerate(masks):
            gs,rs=possible(m)
            if gs and first[0] is None: first[0]=nread
            if rs and first[1] is None:
                first[1]=nread;break
        assert target==tuple(first),(row['id'],method,b['cache'],b['order'],target,first)
start=time.monotonic()
for row in data:
    for m in ('bird','spider'):judge(row,m)
stats=dict(bills=sum(map(len,ledger.values())),rows=len(data),distinct_masks=N_masks,hypothetical_worlds=N_worlds)
(dest/'stop-review.json').write_text(json.dumps(stats,indent=2)+'\n')
print(stats,time.monotonic()-start)
