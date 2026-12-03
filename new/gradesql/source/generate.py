"""SSH worker only. Generate four fresh SQL draws, save private text and anonymous acquisition costs."""
from hashlib import sha256
import json
from pathlib import Path
import re
import time
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from acquire import write

SYSTEM='Write a single read-only SQLite query answering the request. Use the provided schema identifiers. Return only SQL inside a ```sql code block.'


def extract(raw):
    blocks = re.findall(r'```sql\s*(.*?)\s*```',raw,flags=re.I|re.S)
    if blocks: return blocks[-1].strip()
    raw=raw.strip()
    return raw if re.match(r'^(SELECT|WITH)\b',raw,re.I) else ''


def main():
    began=time.monotonic(); path='weights/generator'
    tokenizer=AutoTokenizer.from_pretrained(path)
    model=AutoModelForCausalLM.from_pretrained(path,torch_dtype=torch.bfloat16).to('cuda').eval()
    torch.cuda.synchronize();write('setup-generator-load.json',{'seconds':time.monotonic()-began})
    rows=json.loads(Path('private-input.json').read_bytes());complete=[];cost=[]
    for row in rows:
        dest=Path('private-generation')/f"{row['q']}.json";dest.parent.mkdir(exist_ok=True)
        if not row['available']:
            complete.append([]);cost.append(dict(q=row['q'],missing=True,input_tokens=0,output_tokens=[],seconds=0.));continue
        if not dest.exists():
            msg=[{'role':'system','content':SYSTEM},{'role':'user','content':row['ddl']+'\n\n'+row['question']}]
            prompt=tokenizer.apply_chat_template(msg,tokenize=False,add_generation_prompt=True)
            inputs=tokenizer(prompt,return_tensors='pt').to('cuda');n=inputs.input_ids.shape[1]
            seed=6120100+row['q'];torch.manual_seed(seed);torch.cuda.manual_seed_all(seed)
            torch.cuda.synchronize();start=time.monotonic()
            with torch.inference_mode(): generated=model.generate(**inputs,do_sample=True,temperature=.7,top_p=.9,top_k=0,num_return_sequences=4,max_new_tokens=128,pad_token_id=tokenizer.eos_token_id)
            torch.cuda.synchronize();elapsed=time.monotonic()-start;slots=[];counts=[]
            for tail in generated[:,n:].tolist():
                if tokenizer.eos_token_id in tail: tail=tail[:tail.index(tokenizer.eos_token_id)+1]
                counts.append(len(tail)); slots.append(extract(tokenizer.decode(tail,skip_special_tokens=True)))
            write(dest,dict(slots=slots,meta=dict(q=row['q'],input_tokens=n,output_tokens=counts,seconds=elapsed,seed=seed,prompt_hash=sha256(prompt.encode()).hexdigest())))
        record=json.loads(dest.read_bytes());complete.append(record['slots']);cost.append(record['meta'])
        if (row['q']+1)%8==0:print('generated arrivals',row['q']+1,flush=True)
    write('private-pools.json',complete);write('generation.json',cost)

if __name__=='__main__': main()
