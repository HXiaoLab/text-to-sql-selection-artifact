"""Run or resume Linux A100 native database experiments."""
import argparse
from contextlib import contextmanager
from datetime import datetime,timezone
import fcntl
import hashlib
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import platform
import sys
import signal

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/"upstream"))
sys.path.append(str(HERE.parent/"lever"))
from assets import (DATA, SPIDER_ARCHIVE, bird_data, bird_image, decoded, digest,
                    spider_inputs, spider_slots, write_record)


@contextmanager
def exclusive(root):
    root.mkdir(parents=True,exist_ok=True)
    with (root/".engine-run.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("Another process is running this experiment in the same directory.") from error
        yield


def bind(args, env):
    files = list(HERE.glob("*.py"))+list((HERE/"upstream").glob("*.py"))+list(DATA.glob("*json*"))
    files.extend([HERE.parent/"lever/scorer.py",SPIDER_ARCHIVE])
    pin = {p.relative_to(HERE.parent).as_posix(): digest(p) for p in files}
    info = dict(schema=1,stage=args.stage,profile=args.profile,inputs_and_code=pin,
                scorer={k:v for k,v in env.items() if k not in ("warmup_delta","load_and_warmup_ns")},
                python=platform.python_version())
    if args.stage=="native":
        from native import postgres_version
        info["native_versions"] = dict(duckdb=version("duckdb"),sqlglot=version("sqlglot"),
            psycopg=version("psycopg"),postgresql=postgres_version())
    path = args.output/"manifest.json"
    if path.exists():
        if decoded(path) != info:
            raise RuntimeError("Output belongs to a different protocol, input, model, environment or profile")
    else:
        if any(p.name not in {".engine-run.lock","run.log","stdout.log","stderr.log"} and
               (p.name in {"bird","spider","results.json","oracle.json.gz"} or p.name.startswith("block-"))
               for p in args.output.iterdir()):
            raise ValueError("Existing experimental records have no resume manifest")
        write_record(path,info)
    write_record(args.output/"scorer-device.json",env)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path)
    p.add_argument("--stage",choices=("native",))
    p.add_argument("--profile",choices=("smoke","full"),default="full")
    p.add_argument("--model",type=Path)
    args=p.parse_args()
    if not __debug__:
        p.error("Python without optimization is required for archived protocol assertions")
    if not (args.output and args.stage and args.model):
        p.error("--model, --stage and --output are required")
    def interrupted(signum, frame):
        raise KeyboardInterrupt("Termination requested. Completed blocks will be skipped on resume.")
    signal.signal(signal.SIGTERM, interrupted)
    if platform.system()!="Linux":
        raise RuntimeError("Physical A100 experiments require Linux")
    with exclusive(args.output):
        from scorer import Scorer
        from summary import summarize
        requests,reference=spider_inputs()
        if args.profile=="smoke":
            requests=dict(list(requests.items())[:1])
        if args.stage=="native":
            pools,pins=bird_data()
            for db in (pins if args.profile=="full" else ["superhero"]):
                bird_image(db,pins)
        print("Checking weights, A100 and frozen inputs.",flush=True)
        scorer=Scorer(args.model)
        spider=spider_slots(requests,reference,scorer.tok)
        bind(args,scorer.environment)
        logging.getLogger("sqlglot").setLevel(logging.ERROR)
        if args.stage=="native":
            import native
            result=native.run(args,scorer,spider)
        result.update(summarize(args.output,args.stage))
        result.update(stage=args.stage,profile=args.profile,finished_utc=datetime.now(timezone.utc).isoformat())
        write_record(args.output/"results.json",result)
        print(f"Experiment {args.stage} · {result['status']} · results saved to {args.output/'results.json'}",flush=True)
        if result['status']=="partial":
            raise SystemExit(77)


if __name__=="__main__":
    main()
