"""Rebuild 25 closed-loop serving cells for both prepaid delivery contracts."""
import argparse, collections, json
from pathlib import Path
from summarize_e2 import read, stat

def analyze(native,extra,ref):
    all_rows=read(native)+read(extra)
    cells=collections.defaultdict(list)
    refs={(r['id'],r['B']):r for r in read(ref)}
    for r in all_rows:cells[r['concurrency'],r['B'],r['arm']].append(r)
    assert len(all_rows)==100 and len(cells)==50
    summary={}
    for (c,b,a),runs in sorted(cells.items()):
        runs.sort(key=lambda r:r['rep']);assert [r['rep'] for r in runs]==[0,1]
        assert all(len(r['rows'])==100 for r in runs)
        for r in runs:
            for q,s,*_ in r['rows']:
                reference=refs[q,b]; labels=reference['labels' if a=='PG' else 'literals']
                assert labels[reference['winner']]==labels[s]
        w=sum(r['makespan_ns'] for r in runs)
        summary[c,b,a]=dict(qps=200e9/w,rep_qps=[100e9/r['makespan_ns'] for r in runs],
                        time_ms=stat([row[2]/1e6 for r in runs for row in r['rows']]),
                        candidates_per_100=sum(row[3] for r in runs for row in r['rows'])/2,
                        synchronized_forward_fraction=sum(row[4] for r in runs for row in r['rows'])/w)
    paired=[]
    for c,b in sorted({(c,b) for c,b,a in summary}):
        g=summary[c,b,'PG'];r=summary[c,b,'PR']
        paired.append(dict(clients=c,B=b,G=g,R=r,relative_qps_increase_for_G=g['qps']/r['qps']-1,
                      candidate_reduction_for_G=1-g['candidates_per_100']/r['candidates_per_100'],
                      registered_panel='initial' if c<16 and b in (1,4,16) else 'supplement'))
    return paired
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('extra',type=Path);p.add_argument('out',type=Path);a=p.parse_args()
    cells=analyze(a.root/'concurrency.jsonl',a.extra,a.root/'reference.jsonl')
    a.out.write_text(json.dumps(cells,indent=2,sort_keys=True)+'\n')
