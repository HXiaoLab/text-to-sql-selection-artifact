"""Launch each original A100 module serially inside a reconstructed private workspace."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from verify import A, B, ROOT, digest

# stage -> (environment, script, optional --stage, model arguments)
STAGES = {
    "prepaid": ("point", "lever/run.py", "prepaid", {"model": "lever"}),
    "batch": ("point", "lever/run.py", "batch", {"model": "lever"}),
    "native": ("point", "engines/run.py", "native", {"model": "lever"}),
    "generation-vllm": ("point", "lever/run.py", "generation-vllm", {"model": "lever", "generator": "q7"}),
    "grade": ("point", "controls/run.py", "grade", {"model": "grade", "adapter": "adapter"}),
    "flash": ("flash", "controls/run.py", "flash", {"model": "flash"}),
    "lever-full": ("point", "controls/full_lever.py", None, {"model": "lever"}),
}
NAMES = [*STAGES, "matrices", "judges", "quality"]


def python(family):
    override = os.environ.get("A100_" + family.upper() + "_PYTHON")
    return Path(override).absolute() if override else ROOT/".envs"/family/"bin/python"


def call(family, *args, cwd=A, capture=False):
    result = subprocess.run([python(family), "-B", "-u", *map(str, args)],
                            cwd=cwd, check=True, stdout=subprocess.PIPE if capture else None, text=True)
    return result.stdout.strip().splitlines()[-1] if capture else None


def prepare():
    if platform.system() != "Linux" or sys.version_info[:2] not in ((3,11), (3,12)):
        raise RuntimeError("GPU environment setup requires Linux and Python 3.11 or 3.12")
    for family in ("point", "vllm", "flash"):
        py = python(family)
        if not os.environ.get("A100_" + family.upper() + "_PYTHON"):
            if not py.exists():
                subprocess.run([sys.executable, "-m", "venv", py.parent.parent], check=True)
            call(family, "-m", "pip", "install", "-r", A/"locks"/f"{family}-{sys.version_info.minor}.txt")
        for key in {"point":["lever","grade","adapter"],"vllm":["q7","q14","q32"],"flash":["flash"]}[family]:
            call(family, "models.py", key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["list","prepare","smoke","run"])
    parser.add_argument("--only", choices=NAMES, nargs="+")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Enable assertions")
    if args.action == "list":
        print(*NAMES)
        return
    os.environ.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", TOKENIZERS_PARALLELISM="false",
                      HF_HUB_DISABLE_TELEMETRY="1", VLLM_NO_USAGE_STATS="1", DO_NOT_TRACK="1")
    if args.action == "prepare":
        prepare()
        return
    if platform.system() != "Linux" or not (B/"SHA256SUMS.json").is_file():
        parser.error("Run verify.py in the private workspace. Measurement requires Linux.")
    if not os.environ.get("CUDA_VISIBLE_DEVICES", "").strip() or "," in os.environ["CUDA_VISIBLE_DEVICES"]:
        parser.error("Expose exactly one allocated A100 with CUDA_VISIBLE_DEVICES")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    os.environ.setdefault("A100_BIRD_DB", str(ROOT/"source/db"))
    smoke = args.action == "smoke"
    profile = "smoke" if smoke else "full"
    results = ROOT/("capture-smoke" if smoke else "capture")
    stages = args.only or [s for s in NAMES if not (smoke and s=="matrices")]
    if smoke and "matrices" in stages:
        parser.error("Use the fixture in verify.py or collect the full matrices")
    with (ROOT/".capture.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        results.mkdir(exist_ok=True)
        signature = {str(p.relative_to(ROOT)):digest(p) for p in sorted(A.rglob("*"))
                     if p.is_file() and p.suffix in (".py",".txt",".json",".gz",".zip")}
        follow = B/"SHA256SUMS.json"
        for rel, expected in json.loads(follow.read_text()).items():
            if digest(B / rel) != expected:
                raise ValueError("Follow-up code or input changed " + rel)
        signature["followup"] = digest(follow)
        signature["launcher"] = digest(Path(__file__))
        manifest = results/"inputs.json"
        if manifest.exists() and json.loads(manifest.read_text()) != signature:
            raise ValueError("Capture inputs changed. Use a new workspace.")
        manifest.write_text(json.dumps(signature,indent=2)+"\n")
        for name in stages:
            family = STAGES[name][0] if name in STAGES else ("point" if name=="quality" else "vllm")
            print("Collecting", name, profile, flush=True)
            call(family, "-c", "import torch; assert torch.cuda.device_count()==1; "
                 "p=torch.cuda.get_device_properties(0); "
                 "assert 'A100' in p.name and 'MIG' not in p.name and p.total_memory>75e9")
            if name in STAGES:
                _, script, stage, models = STAGES[name]
                options = ["--stage",stage] if stage else []
                for flag, key in models.items():
                    options.extend(["--"+flag, call(family, "models.py", key, capture=True)])
                if name == "generation-vllm":
                    options.extend(["--vllm-python",python("vllm")])
                call(family, script, "--output", results/name, "--profile", profile, *options)
            elif name == "matrices":
                call(family, "matrices.py", "--output", results/name, cwd=B)
            elif name == "judges":
                os.environ["RERUN_OUT"] = str(ROOT/"capture/judges")
                call(family, "run.py", "smoke" if smoke else "run", cwd=B)
            else:
                call(family, "grade/grade.py", "smoke" if smoke else "run", results/"quality", cwd=B)


if __name__ == "__main__":
    main()
