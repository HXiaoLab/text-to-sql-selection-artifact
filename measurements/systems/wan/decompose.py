"""Produce additive substage clocks for the original end-to-end ledger and separate observed transport probe."""
import argparse,csv,gzip,json,math
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

def merge(iv):
    total=0;last=-1
    for a,b in sorted(iv):
        if b>last:total+=b-max(last,a);last=b
    return total

def aggregate(records,parts,name):
    ordered=sorted(records,key=lambda r:r['total'])
    ans=[]
    for metric,p in [('mean',None),('p50',.5),('p90',.9),('p95',.95),('p99',.99)]:
        if p is None:rr={k:mean(i[k] for i in records) for k in parts}
        else:
            x=p*(len(ordered)-1);a=ordered[math.floor(x)];b=ordered[math.ceil(x)]
            rr={k:a[k]+(b[k]-a[k])*(x-math.floor(x)) for k in parts}
        ans.append(dict(**name,stat=metric,observations=len(records),**{k+'_ms':v/1e6 for k,v in rr.items()}))
    return ans

def save(p,arr):
    with p.open('w') as f:
        w=csv.DictWriter(f,fieldnames=arr[0]);w.writeheader();w.writerows(arr)

def main():
    a=argparse.ArgumentParser();a.add_argument('source');a.add_argument('probe',type=Path);a.add_argument('dest',type=Path);arg=a.parse_args()
    arg.dest.mkdir(exist_ok=True)
    native={};component={}
    with ZipFile(arg.source) as z:
        for name in z.namelist():
            if not name.startswith('records/block-'):continue
            b=json.loads(z.read(name));a=b['arm'];l=b['load'];out=native.setdefault((a,l),[])
            for r in b['rows']:
                total=r['end_ns']-r['start_ns'];score=round(sum(s['ms']*1e6 for s in r['forwards']))
                acq=merge((c['begin_ns'],c['end_ns']) for c in r['captures'])
                remain=total-score-acq;assert remain>=-3
                out.append(dict(total=total,verifier_including_wait=score,acquisition=acq,other=remain))
            if b['rep']>1:continue
            fp=arg.probe/(Path(name).name+'.gz')
            if not fp.exists():continue
            b2=json.loads(gzip.decompress(fp.read_bytes()));frames=b2['frames']
            assert len(frames)==sum(len(r['rpc']) for r in b['rows'])
            grouped={}
            for r in frames:
                st=grouped.setdefault(r['id'],dict(total=0,request_encode=0,remote_sql_fetch=0,remote_result_encode=0,transport_residual=0,client_decode_hash=0))
                sql=sum(i['sql_fetch_ns'] for i in r['queries']);enc=sum(i['encode_ns'] for i in r['queries']);rest=r['rpc_ns']-sql-enc
                assert rest>=0
                for k,v in dict(total=r['total_ns'],request_encode=r['request_ns'],remote_sql_fetch=sql,remote_result_encode=enc,transport_residual=rest,client_decode_hash=r['decode_hash_ns']).items():st[k]+=v
            oo=component.setdefault((a,l),[])
            for r in b['rows']:oo.append(grouped.get(r['id'],dict(total=0,request_encode=0,remote_sql_fetch=0,remote_result_encode=0,transport_residual=0,client_decode_hash=0)))
    for output,groups,parts in [('selector',native,['total','verifier_including_wait','acquisition','other']),('instrumented-acquisition',component,['total','request_encode','remote_sql_fetch','remote_result_encode','transport_residual','client_decode_hash'])]:
        rows=[]
        for (arm,load),records in sorted(groups.items()):
            assert len(records)==(500 if output=='selector' else 200)
            rows.extend(aggregate(records,parts,dict(arm=arm,clients=load)))
        save(arg.dest/(output+'.csv'),rows)
if __name__=='__main__':main()
