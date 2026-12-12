#!/usr/bin/env python3
"""Run or resume one fresh Linux A100 LEVER stage in its own output directory."""
import argparse
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import time
import uuid

from inputs import PANEL_SHA, panel
from journal import Journal, save
from scorer import Scorer, STATE_SHA, DATA, checksum

STAGES=("prepaid","batch","generation-vllm")


def code_digest():
    here=Path(__file__).resolve().parent
    return sha256("".join(p.name+":"+checksum(p)+"\n" for p in sorted(here.glob("*.py"))).encode()).hexdigest()


def identity(stage,profile):
    return dict(stage=stage,profile=profile,source_panel_sha256=PANEL_SHA,verifier_sha256=STATE_SHA,
                code_sha256=code_digest(),generation_model=json.loads((DATA/"qwen-files.json").read_text())["revision"]
                if stage.startswith("generation") else None)


def run(args):
    if not __debug__:
        raise ValueError("Launch Python without -O so the original contract assertions execute.")
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    with (out/".lock").open("a") as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("An active worker already owns this stage directory.") from exc
        desc=identity(args.stage,args.profile)
        recipe=out/"run.json"
        if recipe.exists() and json.loads(recipe.read_text())!=desc:
            raise ValueError("Stage, profile, code or checkpoint identity differs from this directory.")
        if not recipe.exists():
            foreign=set(p.name for p in out.iterdir())-{".lock"}
            if foreign:
                raise ValueError(f"Choose a fresh stage directory or a previous LEVER run: {sorted(foreign)}")
            save(recipe,desc)
        if (out/"summary.json").exists():
            print(f"Already complete: {out/'summary.json'}",flush=True)
            return
        started=time.time()
        status=out/"status.json"
        save(status,dict(status="running",started_unix=started,**desc))
        journal=Journal(out)
        try:
            with panel(args.stage,args.profile,out) as (qs,conns,images,sigs):
                model=Scorer(args.model)
                model.journal=journal
                env=model.environment
                env["gpu_uuid"]=str(getattr(model.torch.cuda.get_device_properties(0),"uuid","unavailable"))
                env["started_unix"]=started
                stable={k:v for k,v in env.items() if k not in {"gpu_uuid","started_unix","load_and_warmup_ns","warmup_delta"}}
                old=journal.get("environment","stable")
                if old is None:
                    journal.add("environment","stable",stable)
                elif stable!=old:
                    raise ValueError("The resumed scorer/software stack differs from the original stage.")
                journal.session=uuid.uuid4().hex
                journal.add("sessions",journal.session,env)
                save(out/"environment.json",env)
                journal.export("sessions","sessions.jsonl")
                print(f"{args.stage} {args.profile}: {len(qs)} questions on {env['device']}",flush=True)
                from services import prepaid, batch
                if args.stage=="generation-vllm":
                    from generation import generation
                    from vllm_backend import resident_vllm
                    with resident_vllm(args.generator,args.vllm_python,out) as online:
                        results=generation(qs,conns,model,args.generator,out,args.profile=="smoke",online)
                else:
                    worker={"prepaid":prepaid,"batch":batch}[args.stage]
                    results=worker(qs,conns,model,sigs,out,args.profile=="smoke")
                save(out/"summary.json",dict(status="complete",stage=args.stage,profile=args.profile,
                     questions=len(qs),databases=len(conns),panel_slots=sum(len(q["programs"]) for q in qs),
                     source="fresh Qwen on the same A100" if args.stage.startswith("generation") else "archived Codex candidates, fresh A100 scores",
                     sessions=sum(1 for _ in journal.rows("sessions")),**results))
            save(status,dict(status="complete",ended_unix=time.time(),**desc))
            print(f"Complete: {out/'summary.json'}",flush=True)
        except BaseException as exc:
            save(status,dict(status="interrupted",ended_unix=time.time(),error=f"{type(exc).__name__}: {exc}",**desc))
            raise
        finally:
            journal.db.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage",choices=STAGES)
    p.add_argument("--profile",choices=("smoke","full"),default="smoke")
    p.add_argument("--model",type=Path,help="pinned local LEVER checkpoint directory")
    p.add_argument("--generator",type=Path,help="pinned local Qwen BF16 checkpoint directory")
    p.add_argument("--vllm-python",type=Path,help="vLLM 0.11.1 environment Python, for generation-vllm")
    p.add_argument("--output",type=Path,help="stage-specific, resumable output directory")
    args=p.parse_args()
    if not all((args.stage,args.model,args.output)):
        p.error("--stage, --model and --output are required for measurement")
    if args.stage.startswith("generation") and not args.generator:
        p.error("--generator is required for fresh generation")
    if args.stage=="generation-vllm" and not args.vllm_python:
        p.error("--vllm-python is required for generation-vllm")
    run(args)



if __name__=="__main__":
    main()
