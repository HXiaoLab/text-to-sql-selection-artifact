"""Run the frozen eight-draw generation on a CUDA worker. Emit a hash-only seal."""
import os
os.environ.setdefault("TRANSFORMERS_OFFLINE","1")
os.environ.setdefault("TOKENIZERS_PARALLELISM","false")
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import re
from time import perf_counter

import torch
from transformers import AutoTokenizer, GenerationConfig, Qwen3_5ForConditionalGeneration

from intake import save, sha


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("root",type=Path)
    parser.add_argument("--n",type=int,choices=(48,),default=48)
    parser.add_argument("--model-dir",type=Path)
    args=parser.parse_args()
    root=args.root.resolve()
    model_dir=(args.model_dir or root/"model").resolve()
    with (model_dir/"model.safetensors").open("rb") as f:
        assert hashlib.file_digest(f,"sha256").hexdigest()=="e3dc91463914589c961195f0d599b64ad5a448505d357ab4cac3b9e29acdf0e2"
    assert torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    torch.set_num_threads(3)
    rows=json.loads((root/"inputs-private.json").read_bytes())
    assert len(rows)==args.n
    start=perf_counter()
    tok=AutoTokenizer.from_pretrained(model_dir,local_files_only=True)
    model=Qwen3_5ForConditionalGeneration.from_pretrained(model_dir,local_files_only=True,dtype=torch.bfloat16,attn_implementation="sdpa").eval().to("cuda")
    torch.cuda.synchronize()
    assert next(model.parameters()).dtype==torch.bfloat16
    gencfg=GenerationConfig(max_new_tokens=224, do_sample=True,temperature=1, top_k=20, top_p=.95,
                            repetition_penalty=1, num_beams=1,use_cache=True,
                            pad_token_id=tok.pad_token_id,eos_token_id=model.generation_config.eos_token_id)
    eos=gencfg.eos_token_id
    stops={eos} if isinstance(eos,int) else set(eos)
    environment={"hardware":torch.cuda.get_device_name(),"torch":torch.__version__,"cuda":torch.version.cuda,
                 "python":platform.python_version(),"transformers":version("transformers"),"sqlite_precision":"BF16",
                 "attention":"sdpa", "startup_sec":perf_counter()-start,"tokenizer_version":version("tokenizers"),
                 "end_token_ids":sorted(stops),"padding_id":tok.pad_token_id,
                 "torch_bf16":bool(torch.cuda.is_bf16_supported())}
    save(root/"generation-environment.json",environment)
    output=root/"generated-private.jsonl"
    sampling_start=perf_counter()
    done={q["id"] for q in (json.loads(x) for x in output.read_bytes().splitlines())} if output.exists() else set()
    with torch.inference_mode(), output.open("a",encoding="utf-8",newline="\n") as f:
        for row in rows:
            if row["id"] in done:continue
            if perf_counter()-sampling_start >= 2700:
                raise TimeoutError("registered 45 minute generation limit")
            assert sha(row["prompt"])==row["prompt_sha"]
            t=perf_counter()
            rendered=tok.apply_chat_template([{"role":"user","content":row["prompt"]}],tokenize=False,
                        add_generation_prompt=True,enable_thinking=False)
            ids=tok.encode(rendered,add_special_tokens=False)
            inputs=torch.tensor([ids]*8,dtype=torch.long,device="cuda")
            torch.manual_seed(row["seed"])
            torch.cuda.manual_seed_all(row["seed"])
            seq=model.generate(input_ids=inputs,attention_mask=torch.ones_like(inputs),
                               generation_config=gencfg)
            torch.cuda.synchronize()
            generated=seq[:,len(ids):].tolist()
            lengths=[];sql=[];texts=[];ended=[]
            for draw in generated:
                stop=next((i for i,v in enumerate(draw) if v in stops),len(draw))
                ended.append(stop<len(draw))
                length=stop+int(stop<len(draw))
                text=tok.decode(draw[:length],skip_special_tokens=True,clean_up_tokenization_spaces=False)
                blocks=re.findall(r"```sql\s*(.*?)```",text,re.I|re.S)
                sql.append(blocks[-1].strip() if blocks else "")
                lengths.append(length);texts.append(text)
            r={"id":row["id"],"cluster":row["cluster"],"seed":row["seed"],"db":row["db"],
               "prompt_sha":row["prompt_sha"],"input_token_sha":sha(json.dumps(ids,separators=(",",":"))),
               "token_count":len(ids),"lengths":lengths,"ended":ended,"sql":sql,"completions":texts,
               "ms":1000*(perf_counter()-t)}
            print(json.dumps(r,ensure_ascii=False,separators=(",",":")),file=f,flush=True)
            done.add(row["id"])
            print(f"completed {len(done)}/{len(rows)} in {r['ms']/1000:.2f} s",flush=True)
    recorded=[json.loads(line) for line in output.read_bytes().splitlines()]
    assert [r["id"] for r in recorded]==[r["id"] for r in rows]
    seal=[{k:v for k,v in r.items() if k not in ("sql","completions")}|{"sql_sha":list(map(sha,r["sql"])),"completion_sha":list(map(sha,r["completions"]))} for r in recorded]
    save(root/"generation-seal.json",seal)
if __name__=="__main__":main()
