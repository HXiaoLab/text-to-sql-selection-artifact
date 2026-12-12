"""Managed vLLM 0.11.1 loopback server for five real Qwen draws on the LEVER GPU."""
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError, URLError

from generation import SYSTEM, clean_sql, verify_qwen
from policy import sha


class OnlineGenerator:
    def __init__(self,base,url_opener,revision,eos):
        self.base=base
        self.client=url_opener
        self.revision=revision
        self.eos=set(eos if isinstance(eos,list) else [eos])

    def draws(self,q,ddl,start):
        seed=int(sha(f"e5-hf-v1/{q['id']}/{start}".encode())[:8],16)
        body=dict(model="qwen-lever",messages=[
            {"role":"system","content":SYSTEM},
            {"role":"user","content":f"SQLite schema:\n{ddl}\nQuestion: {q['question']}"}
        ],n=5,seed=seed,temperature=.7,top_p=.9,top_k=40,max_tokens=192,
                  repetition_penalty=1.,logprobs=True,top_logprobs=0,return_token_ids=True,stream=False)
        req=Request(self.base+"/v1/chat/completions",data=json.dumps(body).encode(),
                    headers={"Content-Type":"application/json"})
        try:
            with self.client.open(req,timeout=600) as f:
                response=json.load(f)
        except HTTPError as e:
            raise RuntimeError(f"Local vLLM returned HTTP {e.code}: {e.read(1000).decode(errors='replace')}") from e
        choices=sorted(response["choices"],key=lambda x:x["index"])
        if [c["index"] for c in choices]!=list(range(5)):
            raise ValueError("The vLLM response does not contain five distinct draw slots")
        calls=[]
        for c in choices:
            ids=c["token_ids"]
            logs=[x["logprob"] for x in c["logprobs"]["content"]]
            if len(ids)!=len(logs) or any(not math.isfinite(x) or x>1e-6 for x in logs):
                raise ValueError("Incomplete or invalid chosen-token logprobs from vLLM")
            end=next((i for i,t in enumerate(ids) if t in self.eos),len(ids))
            raw=c["message"]["content"].strip()
            calls.append(dict(slot=start+c["index"],seed=seed,sql=clean_sql(raw),raw=raw,prior=sum(logs[:end]),
                              prompt_tokens=response["usage"]["prompt_tokens"],token_ids=ids[:end],logprobs=logs[:end],
                              stop_token_id=ids[end] if end<len(ids) else None,finish=c["finish_reason"]))
        return calls


@contextmanager
def resident_vllm(path,interpreter,out):
    path=Path(path).resolve()
    revision=verify_qwen(path)
    eos=json.loads((path/"generation_config.json").read_text())["eos_token_id"]
    version=subprocess.check_output([str(interpreter),"-c",
         "from importlib.metadata import version; print(version('vllm'),version('torch'))"],text=True).strip()
    if not (version.split()[0]=="0.11.1" and version.split()[1].split("+")[0]=="2.9.0"):
        raise RuntimeError(f"Expected vLLM 0.11.1 and PyTorch 2.9.0, found {version}")
    with socket.socket() as port_socket:
        port_socket.bind(("127.0.0.1",0))
        port=port_socket.getsockname()[1]
    flags=["--host","127.0.0.1","--port",str(port),"--model",str(path),
           "--served-model-name","qwen-lever","--tensor-parallel-size","1","--dtype","bfloat16",
           "--max-model-len","8192","--max-num-seqs","16","--gpu-memory-utilization","0.55",
           "--enable-prefix-caching","--logprobs-mode","processed_logprobs","--seed","0",
           "--generation-config","vllm","--disable-log-requests"]
    cmd=[str(interpreter),"-m","vllm.entrypoints.openai.api_server",*flags]
    base=f"http://127.0.0.1:{port}"
    opener=build_opener(ProxyHandler({}))
    env={**os.environ,"HF_HUB_OFFLINE":"1","TRANSFORMERS_OFFLINE":"1",
         "VLLM_NO_USAGE_STATS":"1","DO_NOT_TRACK":"1","VLLM_WORKER_MULTIPROC_METHOD":"spawn"}
    with (out/"vllm-server.log").open("ab") as log:
        guard=subprocess.Popen([sys.executable,str(Path(__file__).with_name("server_guard.py")),*cmd],
                               stdin=subprocess.PIPE,stdout=log,stderr=subprocess.STDOUT,env=env,start_new_session=True)
        try:
            # The guard sees EOF even if the scheduler kills the parent without a Python finally.
            for attempt in range(600):
                if guard.poll() is not None:
                    raise RuntimeError(f"vLLM startup exited with status {guard.returncode}. See {out/'vllm-server.log'}")
                try:
                    with opener.open(base+"/v1/models",timeout=2) as f:
                        if any(v["id"]=="qwen-lever" for v in json.load(f)["data"]):
                            break
                except (URLError,TimeoutError,OSError):
                    pass
                if attempt%15==0: print(f"Waiting for local vLLM, attempt {attempt+1}/600",flush=True)
                time.sleep(2)
            else: raise TimeoutError("vLLM startup timed out; see vllm-server.log")
            yield OnlineGenerator(base,opener,revision,eos)
        finally:
            guard.stdin.close()
            guard.wait(timeout=35)
