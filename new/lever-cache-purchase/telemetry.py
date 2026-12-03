"""Keep machine-independent telemetry, with no names or identities released."""
from pathlib import Path
import csv
import json
import os
import subprocess
import sys
import time

def sample(own_pid):
    def query(fields):
        return subprocess.check_output(["nvidia-smi",fields,"--format=csv,noheader,nounits"],text=True,timeout=7)
    gpu=next(csv.reader(query("--query-gpu=utilization.gpu,memory.used,power.draw,temperature.gpu").splitlines()))
    apps=list(csv.reader(query("--query-compute-apps=pid,process_name").splitlines()))
    # Count recognized active compute runtimes; display/desktop apps and the
    # Windows game companion pythonw are recorded as foreground inventory only.
    rival=0
    for pid,path in apps:
        name=os.path.basename(path.strip()).lower()
        if int(pid.strip())!=own_pid and name in {"python.exe","ollama.exe","llama-server.exe","vllm.exe"}:
            rival+=1
    return dict(utc_ns=time.time_ns(),util_pct=int(gpu[0]),used_mib=int(gpu[1]),watts=float(gpu[2]),
                deg_c=int(gpu[3]),other_compute=rival,foreground_inventory_count=len(apps))

if __name__=="__main__":
    with Path(sys.argv[1]).open("x",encoding="utf-8",buffering=1) as f:
        while not Path(sys.argv[2]).exists():
            try:
                print(json.dumps(sample(int(sys.argv[3]))),file=f)
            except (OSError,ValueError,subprocess.SubprocessError) as err:
                print(json.dumps(dict(utc_ns=time.time_ns(),other_compute=0,error_type=type(err).__name__)),file=f)
            time.sleep(4)
