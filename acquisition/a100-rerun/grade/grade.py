"""Run or verify the complete BIRD GradeSQL experiment. No gold labels are loaded."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
PACK_HASH = '52379d09e32fdd00fd647a788fe39aee5f8c897abc3a85b300da0821f2e6e7e0'
BASE = 'dbdd444b3233a3decb600547c8d3cda0e0118c7cfe8085b68a05c519b0e80b01'
ADAPTER = '18464fc6679d9a52a5f6a0252ead20e9f613a7947f60b2f2dabf65e64980c636'
CONFIG = '50e21e1921cd6ae2a487522ff20bf355b02590d4782105a96740acedff331644'
YES, NO = 7414, 2308
SMOKE = (158, 442, 1121)
COUNT = 1534
EXPECTED = 7895
ROWS = ['G','R','G_guard','G_outlier','G_guard_outlier']


def digest(data):
    return sha256(data).hexdigest()


def dumps(x):
    return json.dumps(x, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(',',':')).encode()


def atomic(p,x):
    temp = p.with_suffix('.tmp')
    with temp.open('wb') as f:
        f.write(dumps(x)+b'\n')
        f.flush()
        os.fsync(f.fileno())
    temp.replace(p)


def bind(p,x):
    if p.is_file():
        if json.loads(p.read_bytes())!=x:
            raise ValueError('Configuration or inputs differ from saved results. Use a new output directory.')
    else:
        atomic(p,x)


def token_ids(q,k):
    return q['prefix']+q['items'][k][3]


def seed(h):
    return int(h[:8],16) % 2147483647


def leading(q):
    tier=max(s[1] for s in q['slots'])
    first={}
    for j,(k,t,y) in enumerate(q['slots']):
        if t==tier:
            first.setdefault(k,j)
    return tier,first


def check_pack():
    raw=gzip.decompress((HERE/'inputs.json.gz').read_bytes())
    assert digest(raw)==PACK_HASH
    data=json.loads(raw)
    assert (data['yes'],data['no'])==(YES,NO)
    qs=data['rows']
    assert len(qs)==COUNT
    n=top=longest=0
    for i,q in enumerate(qs):
        assert q['q']==i and len(q['slots'])==8
        klist=list(dict.fromkeys(s[0] for s in q['slots']))
        assert klist==list(range(len(q['items'])))
        assert len(set(tuple(s) for s in q['slots']))==len(klist)
        assert len({x[0] for x in q['items']})==len({x[1] for x in q['items']})==len(klist)
        for k,(h,sql,guarded,suffix) in enumerate(q['items']):
            ids=token_ids(q,k)
            assert digest(struct.pack(f'<{len(ids)}I',*ids))==h and len(sql)==64
            assert guarded in (0,1)
            longest=max(longest,len(ids))
            n+=1
        tier,first=leading(q)
        assert tier in (0,1,2)
        top+=len(first)
    assert (n,top,longest)==(8458,EXPECTED,5484)
    return qs, dict(questions=COUNT,slots=8*COUNT,verified_input_keys=n,
                   target_scores=top,max_prompt_tokens=longest,input_sha256=PACK_HASH)


def cert(q,values):
    tier,first=leading(q)
    keys=list(first)
    assert list(values)==keys and all(math.isfinite(v) and 0<=v<=1 for v in values.values())
    ref=max(keys,key=values.__getitem__)
    assert first[ref]==max(range(8),key=lambda j:(q['slots'][j][1],values.get(q['slots'][j][0],0),-j))
    result=dict(q=q['q'],reference_slot=first[ref],reference_text=ref,
                sql_hash=q['items'][ref][1],leading_tier=tier,full=len(first))
    # A possible winner can take its maximum while all unknown opponents take zero.
    def stop(order,labels):
        paid={}
        for i in range(len(keys)+1):
            floor={k:paid.get(k,0.) for k in keys}
            live=[k for k in keys if max(keys,key=lambda j:paid.get(k,1.) if j==k else floor[j])==k]
            assert ref in live
            if len({labels[k] for k in live})==1:
                pick=live[0]
                assert labels[pick]==labels[ref]
                return i,first[pick]
            k=order[i]
            paid[k]=values[k]
        raise AssertionError('Uncertified complete score vector')
    result['R'],result['R_slot']=stop(keys,{k:k for k in keys})
    assert result['R_slot']==first[ref]
    for guard,name in ((False,'G'),(True,'G_guard')):
        labels={k:('text',k) if not tier or (guard and not q['items'][k][2])
                else ('result',q['slots'][j][2]) for k,j in first.items()}
        dissent=[k for k in keys if labels[k]!=labels[keys[0]]]
        active=len(keys)>=3 and len(dissent)==1
        order=dissent+[k for k in keys if k!=dissent[0]] if active else keys
        result[name],result[name+'_slot']=stop(keys,labels)
        result[name+'_trigger']=int(active)
        result[name+'_outlier'],result[name+'_outlier_slot']=stop(order,labels)
        assert result[name+'_outlier']<=result[name]+1
    assert 0<=result['G']<=result['G_guard']<=result['R']<=len(keys)
    return result


def selfcheck(qs):
    # Synthetic values exercise ties and singleton ordering. Never used by run().
    acc=Counter()
    for q in qs:
        tier,first=leading(q)
        vals={k:(int(q['items'][k][0][:4],16)%3)/2 for k in first}
        x=cert(q,vals)
        acc.update({k:x[k] for k in ('full','G_trigger','G_guard_trigger')})
    assert tuple(acc[k] for k in ('full','G_trigger','G_guard_trigger'))==(EXPECTED,168,73)
    for j in SMOKE:
        _,first=leading(qs[j])
        for v in (0.,1.):
            assert cert(qs[j],dict.fromkeys(first,v))['reference_slot']==min(first.values())


def code_hash():
    return digest(b''.join((HERE/p).read_bytes() for p in ['grade.py','native_scalar.py','loader.py']))


def validate_device(info):
    # One CUDA-visible, full 80 GB A100. No host name, serial or UUID is recorded.
    name=info['device'].upper()
    if not (info['visible_devices']==1 and 'A100' in name and 'MIG' not in name
            and info['compute_capability']==[8,0] and 75*(1<<30)<=info['memory_bytes']<=84*(1<<30)):
        raise ValueError('Expose exactly one full A100 80 GB GPU. Partitioned devices are unsupported.')


def open_model(scratch,out):
    from models import resolve
    import torch
    from transformers import AutoTokenizer, BatchEncoding
    from native_scalar import score
    from loader import load
    import importlib.metadata
    import hashlib
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA is unavailable.')
    device=dict(device=torch.cuda.get_device_name(0),visible_devices=torch.cuda.device_count(),
                memory_bytes=torch.cuda.get_device_properties(0).total_memory,
                compute_capability=list(torch.cuda.get_device_capability(0)))
    validate_device(device)
    base,adapter=map(Path,(resolve('grade'),resolve('adapter')))
    for p,h in ((base/'model.safetensors',BASE),(adapter/'adapter_model.safetensors',ADAPTER),
                (adapter/'adapter_config.json',CONFIG)):
        with p.open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==h
    tok=AutoTokenizer.from_pretrained(base,local_files_only=True)
    assert [tok.convert_tokens_to_ids(t) for t in ('ĠYes','ĠNo')]==[YES,NO]
    model,placement=load(base,adapter,scratch)
    assert model.dtype==torch.float16 and all(v==0 for v in placement.values())
    versions={k:importlib.metadata.version(k) for k in ('torch','transformers','tokenizers','peft','accelerate','safetensors')}
    decoding={k:getattr(model.generation_config,k) for k in
              ('bos_token_id','eos_token_id','pad_token_id','do_sample','temperature','top_k','top_p','repetition_penalty')}
    record=dict(versions=versions,python=list(sys.version_info[:3]),cuda=torch.version.cuda,
                **device,precision=16,decoding=decoding)
    ident=dict(code_sha256=code_hash(),input_sha256=PACK_HASH,base_sha256=BASE,adapter_sha256=ADAPTER,
               config_sha256=CONFIG,environment_sha256=digest(dumps(record)),environment=record)
    bind(out/'identity.json',ident)
    def forward(ids,h):
        x=torch.tensor([ids],dtype=torch.long,device='cuda')
        inp=BatchEncoding({'input_ids':x,'attention_mask':torch.ones_like(x)})
        return score(model,inp,YES,NO,seed(h))
    return forward,ident


def package(q,raw,ident):
    _,first=leading(q)
    assert len(raw)==len(first)
    vals={}
    for k,v in zip(first,raw,strict=True):
        h,sql,_,_=q['items'][k]
        assert set(v)=={'key','hash','sql_hash','tokens','seed','score','decision_position','decoded_length','seconds'}
        assert (v['key'],v['hash'],v['sql_hash'],v['tokens'],v['seed'])==(k,h,sql,len(token_ids(q,k)),seed(h))
        assert 0<=v['decision_position']<=v['decoded_length']<=10 and v['decoded_length']>=1
        assert v['decision_position'] or v['score']==.5
        assert math.isfinite(v['seconds']) and v['seconds']>=0
        vals[k]=v['score']
    row={**cert(q,vals),'scores':raw,'identity_sha256':digest(dumps(ident))}
    return {**row,'payload_sha256':digest(dumps(row))}


def path(out,q):
    return out/'questions'/f"q{q['q']:04}.json"


def validated(out,q,ident):
    old=json.loads(path(out,q).read_bytes())
    if old!=package(q,old['scores'],ident):
        raise ValueError(f"Question {q['q']} failed file or configuration checks.")
    return old


def acquire(which,out):
    (out/'questions').mkdir(exist_ok=True)
    with TemporaryDirectory(prefix='grade-model-') as tmp:
        forward,ident=open_model(Path(tmp),out)
        start=time.monotonic()
        pending=[q for q in which if not path(out,q).exists()]
        total=sum(len(leading(q)[1]) for q in pending)
        count=0
        for pos,q in enumerate(which,1):
            if path(out,q).exists():
                validated(out,q,ident)
                continue
            scores=[]
            for k in leading(q)[1]:
                h,sql,_,_=q['items'][k]
                ids=token_ids(q,k)
                v,at,n,t=forward(ids,h)
                scores.append(dict(key=k,hash=h,sql_hash=sql,tokens=len(ids),seed=seed(h),
                                   score=v,decision_position=at,decoded_length=n,seconds=t))
                count+=1
            atomic(path(out,q),package(q,scores,ident))
            if pos%10==0 or pos in (1,len(which)) or len(which)<=3:
                eta=(time.monotonic()-start)*(total-count)/count
                done=20*pos//len(which)
                print(f"GradeSQL [{'#'*done}{'.'*(20-done)}] {pos}/{len(which)} questions · forward passes this run {count}/{total} · estimated remaining time {eta/60:.1f} min",flush=True)


def vertex_check(q,row):
    """Independently verify the stopping and predecessor prefixes on native slots."""
    from itertools import product
    tier,first=leading(q)
    slots=q['slots']
    keys=list(first)
    values={x['key']:x['score'] for x in row['scores']}
    for name in ROWS:
        labels={}
        for k,i in first.items():
            opaque=name=='R' or tier==0 or ('guard' in name and not q['items'][k][2])
            labels[k]=(-1-k) if opaque else slots[i][2]
        order=keys.copy()
        if name.endswith('_outlier') and len(keys)>=3:
            different=[k for k in keys if labels[k]!=labels[keys[0]]]
            if len(different)==1:
                order.remove(different[0])
                order.insert(0,different[0])
        for j in (row[name],row[name]-1):
            if j<0:
                continue
            known={k:values[k] for k in order[:j]}
            live=set()
            for bits in product((0.,1.),repeat=len(keys)-j):
                known.update(zip(order[j:],bits))
                slot=max((i for i,s in enumerate(slots) if s[1]==tier),key=lambda i:known[slots[i][0]])
                live.add(slot)
            certain=len({labels[slots[i][0]] for i in live})==1
            assert certain==(j==row[name])
            if certain:
                assert min(live)==row[name+'_slot'] and row['reference_slot'] in live


def verify(qs,out,mode):
    ident=json.loads((out/'identity.json').read_bytes())
    record=ident['environment']
    validate_device(record)
    assert ident==dict(code_sha256=code_hash(),input_sha256=PACK_HASH,base_sha256=BASE,adapter_sha256=ADAPTER,
                       config_sha256=CONFIG,environment_sha256=digest(dumps(record)),environment=record)
    rows=[validated(out,q,ident) for q in qs]
    for q,row in zip(qs,rows,strict=True):
        vertex_check(q,row)
    fields=['full',*ROWS,'G_trigger','G_guard_trigger']
    receipt=dict(questions=len(rows),**{k:sum(r[k] for r in rows) for k in fields},
                 fwd_seconds=math.fsum(v['seconds'] for r in rows for v in r['scores']),
                 q_sha256=digest(dumps([r['payload_sha256'] for r in rows])))
    if mode!='smoke':
        assert (receipt['questions'],receipt['full'],receipt['G_trigger'],receipt['G_guard_trigger'])==(COUNT,EXPECTED,168,73)
        assert len(list((out/'questions').glob('q*.json')))==COUNT
        if mode=='verify':
            assert json.loads((out/'summary.json').read_bytes())==receipt
        else:
            atomic(out/'summary.json',receipt)
    print(f"GradeSQL verified · {len(rows)} questions and {receipt['full']} eligible scores.",flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('mode',choices=('check','smoke','run','verify'))
    ap.add_argument('out',type=Path)
    a=ap.parse_args()
    if not __debug__ or sys.version_info<(3,11):
        ap.error('Use Python 3.11 or later with assertions enabled.')
    qs,info=check_pack()
    print('GradeSQL verified 1,534 questions, 8,458 input hashes and 7,895 eligible inputs.',flush=True)
    if a.mode=='verify':
        if json.loads((a.out/'check.json').read_bytes())!=info:raise ValueError('Input digest mismatch')
        return verify(qs,a.out,'verify')
    a.out.mkdir(parents=True,exist_ok=True)
    bind(a.out/'check.json',info)
    if a.mode=='check':
        selfcheck(qs)
        print('CPU checks passed for 168 unguarded and 73 guarded triggers, plus all-failure, single-input and longest-input cases.')
        return
    selected=qs if a.mode=='run' else [qs[j] for j in SMOKE]
    if not all(path(a.out,q).exists() for q in selected):
        acquire(selected,a.out)
    verify(selected,a.out,a.mode)

if __name__=='__main__':
    main()
