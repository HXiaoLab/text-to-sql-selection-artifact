"""Offline private packaging only. No DB or model forward. Requires tokenizers."""
import gzip, hashlib, json, re, struct, sys
from pathlib import Path
from tokenizers import Tokenizer

def sha(data):
    return hashlib.sha256(data).hexdigest()

def pack(root, src, tokenizer, out):
    assert not out.exists()
    pins=json.loads((root/'sources.json').read_bytes())
    dev=[]
    for name in ('dev.json','preds.json'):
        raw=(src/name).read_bytes()
        assert sha(raw)==pins['files'][name]
        dev.append(json.loads(raw))
    rows,preds=dev
    assert sha(tokenizer.read_bytes())=='9c5ae00e602b8860cbd784ba82a8aa14e8feecec692e7076590d014d7b7fdafa'
    tok=Tokenizer.from_file(str(tokenizer))
    meta=(root/'roster.jsonl').read_bytes()
    assert sha(meta)=='02b42c925f8e907e136e5bb3e116b893e5a817e7ed2d2f4f70c39f954bfbdf98'
    cap=gzip.decompress((root/'evidence'/'capture.json.gz').read_bytes())
    assert sha(cap)=='3fc6235ea6d6a4f76ada1efc67b47b0d7c3a18e341a8b0644b2acbd114ccb9f2'
    pack={'yes':tok.token_to_id('ĠYes'),'no':tok.token_to_id('ĠNo'),'rows':[]}
    for i,(r,p,m,x) in enumerate(zip(rows,preds,map(json.loads,meta.splitlines()),json.loads(cap),strict=True)):
        assert i==r['question_id']==m['q']==x['q'] and r['db_id']==m['family']==x['family']
        schema=re.search(r'Database Schema:\n(.*?)\nThis schema',p['input_seq'],re.S).group(1).strip()
        for val,name in [(schema,'schema'),(r['question'],'question'),(r['evidence'],'evidence')]:
            assert sha(val.encode())==m[name+'_sha256']
        assert len(p['pred_sqls'])==8 and [sha(s.encode()) for s in p['pred_sqls']]==m['slots_sha256']
        problem=r['question']+r['evidence']
        texts=list(dict.fromkeys(p['pred_sqls']))
        assert len(texts)==len(x['inputs'])==len(x['executions'])
        prompts=[f"Question: {problem}\n{schema}\n{problem}\nSQL: {s}\nIs the SQL correct?" for s in texts]
        items=[]
        for j,(enc,k,e) in enumerate(zip(tok.encode_batch(prompts),x['inputs'],x['executions'],strict=True)):
            ids=enc.ids
            assert len(ids)==k['tokens'] and sha(struct.pack(f"<{len(ids)}I",*ids))==k['hash']
            assert k['key']==e['text']==j and sha(texts[j].encode())==e['sql_hash']
            items.append([k['hash'],e['sql_hash'],int(e['conservative']),ids])
        for s,h in zip(x['slots'],m['slots_sha256'],strict=True):
            assert s['key']==s['text'] and items[s['key']][1]==h
        # One shared token prefix per question, followed by exact suffixes.
        lens=min(len(y[3]) for y in items)
        k=next((n for n,z in enumerate(zip(*(y[3] for y in items))) if len(set(z))>1),lens)
        prefix=items[0][3][:k]
        for item in items:item[3]=item[3][k:]
        pack['rows'].append(dict(q=i,slots=[[s['key'],s['tier'],s['result']] for s in x['slots']],items=items,prefix=prefix))
        if i%250==0: print(i,'prompts checked',flush=True)
    assert len(pack['rows'])==1534 and sum(len(p['items']) for p in pack['rows'])==8458
    blob=json.dumps(pack,separators=(',',':')).encode()
    assert sha(blob) == "52379d09e32fdd00fd647a788fe39aee5f8c897abc3a85b300da0821f2e6e7e0"
    out.write_bytes(gzip.compress(blob,compresslevel=6,mtime=0))
    print('yes/no',pack['yes'],pack['no'],'packed SHA',sha(out.read_bytes()),'content SHA',sha(blob))

if __name__=='__main__':
    if not __debug__: raise ValueError('Enable Python assertions')
    pack(*map(Path,sys.argv[1:]))
