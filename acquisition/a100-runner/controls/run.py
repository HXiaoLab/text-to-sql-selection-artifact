"""Fresh GradeSQL and Flash numerical controls. No historic score is substituted for a forward."""
import argparse
import copy
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import time
from certificates import solve
from flash_certificate import descending, key, sequence

BASE=Path(__file__).resolve().parent
def read(name):
    with gzip.open(BASE/(name+'.json.gz'),'rt') as f: return json.load(f)
def save(path,value):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(value,ensure_ascii=False,indent=1,allow_nan=False)); tmp.replace(path)
def filehash(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def billed(row):
    ordinary=solve(row)
    guarded=copy.deepcopy(row)
    for slot in guarded['slots']:
        if not guarded['executions'][slot['text']]['conservative']:slot['result']=100+slot['text']
    guard=solve(guarded)
    return {'G':ordinary['result_paid'],'R':ordinary['text_paid'],'G_guard':guard['result_paid'],'reference_slot':ordinary['reference_slot'],'result':row['slots'][ordinary['reference_slot']]['result'],'text':row['slots'][ordinary['reference_slot']]['text']}
def verify():
    a,b=read('grade-inputs'),read('grade-reference')
    assert len(a)==len(b)==120
    assert sum(len(q['verifications']) for q in b)==479
    for q,r in zip(a,b,strict=True):
        assert q['q']==r['q']
        assert [hashlib.sha256(s.encode()).hexdigest() for s in q['programs']]==[e['sql_hash'] for e in r['executions']]
    f=read('flash-prompts')
    assert len(f)==4 and len({q['db'] for q in f})==4
    for q in f:
        groups=q['groups']
        assert all(hashlib.sha256(g['prompt'].encode()).hexdigest()==g['prompt_hash'] for g in groups)
        w=max(groups,key=lambda g:key(g,yes_probability(g['historical_logits'])))
        assert w['slot']==q['historical']['slot']
    return a,b,f

def token_hash(ids):
    return hashlib.sha256(struct.pack("<"+"I"*len(ids),*ids)).hexdigest()

def yes_probability(pair):
    yes,no=pair
    if not all(math.isfinite(x) for x in pair):
        raise ValueError("Nonfinite verifier logits")
    delta=yes-no
    if delta>=0:
        return 1/(1+math.exp(-delta))
    exp=math.exp(delta)
    return exp/(1+exp)

def partner_control(model,tok,prompts,labels,reference,device="cuda"):
    ordered=[prompts[v["key"]] for v in reference["verifications"]]
    mixed=first_logits(model,tok,ordered,labels,device=device)
    singleton=[first_logits(model,tok,[p],labels,device=device)[0] for p in ordered]
    result={}
    for name,logits in (("mixed",mixed),("singleton",singleton)):
        row=copy.deepcopy(reference)
        scores=[yes_probability(pair) for pair in logits]
        for verification,scalar in zip(row["verifications"],scores,strict=True):
            verification["score"]=scalar
        result[name]=dict(logits=logits,scores=scores,**billed(row))
    result["keys"]=[v["key"] for v in reference["verifications"]]
    result["partner_varied"]=len(ordered)>1
    return result

def grade(args,inputs,reference):
    import torch
    from transformers import AutoTokenizer
    from native_scalar import score
    from loader import load
    assert filehash(args.model/'model.safetensors')=='dbdd444b3233a3decb600547c8d3cda0e0118c7cfe8085b68a05c519b0e80b01'
    assert filehash(args.adapter/'adapter_model.safetensors')=='18464fc6679d9a52a5f6a0252ead20e9f613a7947f60b2f2dabf65e64980c636'
    assert filehash(args.adapter/'adapter_config.json')=='50e21e1921cd6ae2a487522ff20bf355b02590d4782105a96740acedff331644'
    tok=AutoTokenizer.from_pretrained(args.model,padding_side='left')
    if tok.pad_token_id is None:tok.pad_token=tok.eos_token
    yes,no=[tok.convert_tokens_to_ids(x) for x in ('ĠYes','ĠNo')]
    if yes==no or tok.unk_token_id in (yes,no):
        raise ValueError("Missing distinct GradeSQL decision labels")
    model,placement=load(args.model,args.adapter,args.output/'scratch')
    recs=[]
    pairs=list(zip(inputs,reference,strict=True))
    if args.profile=='smoke':pairs=[next(p for p in pairs if p[1]['role']==role) for role in dict.fromkeys(ref['role'] for ref in reference)]
    for n,(q,old) in enumerate(pairs,1):
        path=args.output/f"grade-q{q['q']}.json"
        if path.is_file(): recs.append(json.loads(path.read_text()));continue
        row=copy.deepcopy(old); new=[]
        texts=['Question: '+q['question']+'\n'+q['schema']+'\n'+q['question']+'\nSQL: '+s+'\nIs the SQL correct?' for s in q['programs']]
        prompts={}
        for text,prompt in enumerate(texts):
            k=next(s['key'] for s in old['slots'] if s['text']==text)
            prompts.setdefault(k,prompt)
        for v in old['verifications']:
            prompt=prompts[v['key']]
            inp=tok(prompt,return_tensors='pt').to('cuda')
            ids=inp.input_ids[0].tolist()
            h=token_hash(ids)
            if v['hash']!=h:raise ValueError(f"tokenizer drift at {q['q']}")
            actual,pos,count,sec=score(model,inp,yes,no,int(h[:8],16)%2147483647)
            new.append(dict(key=v['key'],hash=h,score=actual,old_score=v['score'],seconds=sec,decision_position=pos,decode_length=count))
        row['verifications']=new
        # Deterministic first-token Yes/No normalization is a separate diagnostic
        # from sampled native decoding and its original full-vocabulary Yes probability.
        control=partner_control(model,tok,prompts,[yes,no],old)
        item=dict(q=q['q'],role=old['role'],scores=new,old=billed(old),fresh=billed(row),
                  first_token_control=control)
        save(path,item);recs.append(item);print(f'GradeSQL [{n}/{len(pairs)}] question {q["q"]}',flush=True)
    varied=[r["first_token_control"] for r in recs if r["first_token_control"]["partner_varied"]]
    first_token=dict(definition="First-token pair-normalized Yes probability; no sampled decoding.",
                     partner_questions=len(varied),partner_keys=sum(len(v["keys"]) for v in varied),
                     changed_winner=sum(v["mixed"]["reference_slot"]!=v["singleton"]["reference_slot"] for v in varied),
                     changed_result=sum(v["mixed"]["result"]!=v["singleton"]["result"] for v in varied),
                     changed_text=sum(v["mixed"]["text"]!=v["singleton"]["text"] for v in varied),
                     bills={p:{k:sum(r["first_token_control"][p][k] for r in recs) for k in ("R","G","G_guard")}
                            for p in ("singleton","mixed")})
    by_role={}
    for name in sorted({r["role"] for r in recs}):
        group=[r for r in recs if r["role"]==name]
        by_role[name]=dict(questions=len(group),score_keys=sum(len(r["scores"]) for r in group),
                           **{k:sum(r["fresh"][k] for r in group) for k in ("G","R","G_guard")})
    return dict(first_token_control=first_token, native_by_role=by_role, placement=placement,
                questions=len(recs),score_keys=sum(len(r['scores']) for r in recs),G=sum(r['fresh']['G'] for r in recs),R=sum(r['fresh']['R'] for r in recs),G_guard=sum(r['fresh']['G_guard'] for r in recs),changed_result=sum(r['old']['result']!=r['fresh']['result'] for r in recs),changed_text=sum(r['old']['text']!=r['fresh']['text'] for r in recs))

def first_logits(model,tok,texts,labels,*,special=True,device="cuda"):
    import torch
    tensors=tok(texts,return_tensors='pt',padding=True,add_special_tokens=special).to(device)
    # Explicit positions keep the represented suffix invariant under left padding.
    pos=(tensors.attention_mask.cumsum(-1)-1).clamp_min(0)
    with torch.inference_mode():
        out=model(**tensors,position_ids=pos,use_cache=False,logits_to_keep=1)
    return out.logits[:,-1,labels].float().cpu().tolist()

def flash(args,panel):
    import math
    import torch
    from transformers import AutoConfig,AutoModelForImageTextToText,AutoModelForCausalLM,AutoTokenizer
    if filehash(args.model/'model.safetensors')!='e3dc91463914589c961195f0d599b64ad5a448505d357ab4cac3b9e29acdf0e2':
        raise ValueError("Unexpected Flash checkpoint")
    cfg=AutoConfig.from_pretrained(args.model,local_files_only=True)
    if cfg.model_type!="qwen3_5":
        raise ValueError("The registered Flash model requires the Qwen3.5 architecture")
    cls=AutoModelForImageTextToText if hasattr(cfg,'vision_config') else AutoModelForCausalLM
    model=cls.from_pretrained(args.model,torch_dtype=torch.bfloat16,device_map={'':'cuda:0'}).eval()
    tok=AutoTokenizer.from_pretrained(args.model,padding_side='left')
    if tok.pad_token_id is None:tok.pad_token=tok.eos_token
    labels=[tok.encode(k,add_special_tokens=False) for k in ('Yes','No')]
    assert all(len(k)==1 for k in labels)
    labels=[k[0] for k in labels]
    if labels!=[9175,2665]:raise ValueError('Unexpected Flash Yes/No IDs')
    # The registered Qwen3.5 hybrid recurrent/attention model serves text-only prompts.
    def forward(texts):
        inp=tok(texts,return_tensors='pt',padding=True,add_special_tokens=False).to('cuda')
        torch.cuda.synchronize();start=time.perf_counter()
        with torch.inference_mode():v=model(**inp,use_cache=False,logits_to_keep=1).logits[:,-1,labels].float().cpu().tolist()
        return dict(logits=v,seconds=time.perf_counter()-start)
    rows=[]
    for i,q in enumerate(panel if args.profile=='full' else panel[:1],1):
        path=args.output/f"flash-q{q['q']}.json"
        if path.exists():rows.append(json.loads(path.read_text()));continue
        gs=q['groups'];texts=[tok.apply_chat_template([{'role':'user','content':g['prompt']}],tokenize=False,add_generation_prompt=True,enable_thinking=False) for g in gs]
        for text,g in zip(texts,gs,strict=True):
            ids=tok.encode(text,add_special_tokens=False)
            if len(ids)!=g['tokens'] or token_hash(ids)!=g['hash']:
                raise ValueError(f"Flash input token mismatch at {q['q']}, slot {g['slot']}")
        def winner(logits):
            groups=[dict(g,p_yes=yes_probability(pair)) for g,pair in zip(gs,logits,strict=True)]
            w,calls=sequence(groups,descending(groups))
            assert w==max(groups,key=lambda g:key(g,g['p_yes']))['slot']
            return dict(slot=w,calls=calls)
        solo=[forward([t]) for t in texts];batch=forward(texts)
        historical=winner([g["historical_logits"] for g in gs])
        if historical["slot"]!=q['historical']['slot']:
            raise ValueError("Historical Flash score replay mismatch")
        entry=dict(q=q['q'],db=q['db'],historical=historical,
                   groups=[{k:g[k] for k in ("slot","slots","votes","hash","tokens")} for g in gs],
                   single=winner([r['logits'][0] for r in solo]),mixed=winner(batch['logits']),single_raw=solo,mixed_raw=batch)
        save(path,entry);rows.append(entry);print(f'Flash [{i}/{len(panel)}] question {q["q"]}',flush=True)
    return dict(questions=len(rows),score_keys=sum(len(r['groups']) for r in rows),
                changed_winner=sum(r['mixed']['slot']!=r['single']['slot'] for r in rows),
                historical_to_singleton_changed=sum(r['historical']['slot']!=r['single']['slot'] for r in rows))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--self-test',action='store_true');p.add_argument('--stage',choices=['grade','flash']);p.add_argument('--profile',choices=['smoke','full'],default='full')
    for k in ('model','adapter','output'):p.add_argument('--'+k,type=Path)
    a=p.parse_args();data,ref,pan=verify()
    if a.self_test:
        totals=[billed(x) for x in ref];print('Inputs and all archived certificates verified',len(totals),sum(v['R']-v['G'] for v in totals));sys.exit(0)
    a.output.mkdir(exist_ok=True,parents=True)
    res=grade(a,data,ref) if a.stage=='grade' else flash(a,pan)
    save(a.output/'summary.json',res)
