"""Conditional database-mix sensitivity for paired end-to-end latencies in the 50 published WAN blocks."""
import argparse,csv,itertools,json
from pathlib import Path
from zipfile import ZipFile
import numpy as np
METRICS={'mean':None,'p50':.5,'p90':.9,'p95':.95,'p99':.99}
ARMS=['R','S','SB','U','UB']

def stats(x,db,weights):
    order=np.argsort(x,kind='stable');xs=x[order];ids=db[order]
    ns=np.bincount(db,minlength=19); sums=np.bincount(db,weights=x,minlength=19)
    N=weights@ns; out={'mean':weights@sums/N}
    for name,p in METRICS.items():
        if p is None:continue
        buf=[]
        for b in range(0,len(N),200):
            w=weights[b:b+200];cum=w[:,ids].cumsum(axis=1); t=(N[b:b+len(w)]-1)*p
            lower=np.floor(t).astype(np.int64);upper=np.ceil(t).astype(np.int64)
            a=(cum<=lower[:,None]).sum(axis=1);c=(cum<=upper[:,None]).sum(axis=1)
            buf.append(xs[a]+(xs[c]-xs[a])*(t-lower))
        out[name]=np.concatenate(buf)
    return out

def main():
    ps=argparse.ArgumentParser();ps.add_argument('source');ps.add_argument('dest',type=Path);a=ps.parse_args()
    rows={};groups=set()
    with ZipFile(a.source) as z:
        for f in z.namelist():
            if not f.startswith('records/block-'):continue
            block=json.loads(z.read(f))
            rows.setdefault((block['load'],block['arm']),[]).extend((block['rep'],r['id'],r['db'],(r['end_ns']-r['start_ns'])/1e6) for r in block['rows'])
            groups.update(r['db'] for r in block['rows'])
    groups=sorted(groups);assert len(groups)==19
    rng=np.random.default_rng(20261204); draws=rng.integers(0,len(groups),size=(10000,len(groups)))
    weights=np.stack([(draws==i).sum(axis=1) for i in range(len(groups))],axis=1); weights=np.vstack((np.ones((1,19),int),weights))
    def row(load,arm,metric,v):
        return dict(clients=load,arm=arm,metric=metric,ms=v[0],lo95=np.quantile(v[1:],.025),hi95=np.quantile(v[1:],.975))
    cells=[];diffs=[]
    for load in [1,8]:
        st={}
        for arm in ARMS:
            rr=sorted(rows[load,arm]);assert len(rr)==500
            st[arm]=stats(np.array([i[3] for i in rr]),np.array([groups.index(i[2]) for i in rr]),weights)
            cells.extend(row(load,arm,k,v) for k,v in st[arm].items())
        for a1,b in itertools.combinations(ARMS,2):
            diffs.extend(row(load,a1+'-'+b,k,st[a1][k]-st[b][k]) for k in METRICS)
    a.dest.mkdir(exist_ok=True)
    for f,rr in [('cells',cells),('paired',diffs)]:
        with (a.dest/(f+'.csv')).open('w') as out:
            w=csv.DictWriter(out,fieldnames=rr[0]);w.writeheader();w.writerows(rr)
if __name__=='__main__':main()
