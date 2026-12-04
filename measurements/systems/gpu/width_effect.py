"""Paired change from B=1 and B=16 to the lowest observed single-request B=8."""
import argparse,collections,json,statistics
from pathlib import Path
from summarize_e2 import read,bootstrap,pct

def analyze(path):
    data=read(path);records={(r['id'],r['B'],r['arm'],r['rep']):r for r in data}
    result={}
    for a in ('PG','PR','R','S','U'):
        for old in (1,16):
            qs=collections.defaultdict(list);budget=collections.defaultdict(list)
            for r in data:
                if r['arm']!=a or r['B']!=old:continue
                t=records[r['id'],8,a,r['rep']]
                key=r['db'],r['id']
                qs[key].append((r['elapsed_ns']-t['elapsed_ns'])/1e6)
                budget[key].append(sum(len(z['scores']) for z in r['batches'])-sum(len(z['scores']) for z in t['batches']))
            delta={key:statistics.mean(v) for key,v in qs.items()}
            result[f'{a}:{old}-8']=dict(mean_ms=statistics.mean(delta.values()),
               median_ms=pct(delta.values(),.5),db_ci95=bootstrap(delta,None),q_with_positive_saving=sum(v>0 for v in delta.values()),
               q_with_negative_saving=sum(v<0 for v in delta.values()),mean_candidate_reduction=statistics.mean(statistics.mean(v) for v in budget.values()))
    return result
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('services',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    a.out.write_text(json.dumps(analyze(a.services),indent=2,sort_keys=True)+'\n')
