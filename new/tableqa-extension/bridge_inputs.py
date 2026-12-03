"""Input-only cross-backend check on previous 32 question prompts and tokenizer lengths."""
import argparse
import json
from pathlib import Path
from transformers import AutoTokenizer
from intake import data,prompt,save,sha

def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);args=p.parse_args()
    root=args.root.resolve();local=Path(__file__).parent
    old=json.loads((local/"old-inputs.json").read_bytes())
    old_lengths={int(q["id"]):q["input_tokens"] for q in json.loads((root/"sources/expected-generation-hashes.json").read_bytes())}
    queries=data(root/"sources/qa");tables={q["id"]:q for q in data(root/"sources/tables")}
    tok=AutoTokenizer.from_pretrained(root/"model",local_files_only=True)
    matches,sequence_matches=0,0
    for h in old:
        i=int(h["id"]);q=queries[i];t=tables[q["table_id"]]
        assert t["name"]==h["physical"] and q["table_id"]==h["db"]
        raw=prompt(t,q["question"]);matches+=sha(raw)==h["prompt_sha"]
        assert sha(raw)==h["prompt_sha"]
        msg=tok.apply_chat_template([{"role":"user","content":raw}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
        n=len(tok.encode(msg,add_special_tokens=False))
        sequence_matches+=n==old_lengths[i]
    save(root/"input-bridge.json",{"n":len(old),"old_prompt_sha_matches":matches,
              "historical_input_token_length_matches":sequence_matches,
              "available_historical_token_vector_hashes":0})
if __name__=="__main__":main()
