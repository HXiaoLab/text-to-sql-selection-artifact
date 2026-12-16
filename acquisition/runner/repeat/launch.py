"""Locate the same serving stack as the earlier A100 run."""
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HANDOFF = Path(os.environ.get("A100_14B_HANDOFF_DIR", ROOT.parent)).resolve()
WORK = Path(os.environ.get("A100_14B_WORK", str(HANDOFF / ".a100-14b-runtime"))).expanduser().resolve()
PACKAGES = {"vllm": "0.11.1", "torch": "2.9.0", "transformers": "4.57.6", "huggingface-hub": "0.36.0"}
INSPECT = """import sys,json,importlib.metadata as m
print(json.dumps([list(sys.version_info[:2]),{p:m.version(p).split('+')[0] for p in sys.argv[1:]}]))
"""


def compatible(interpreter):
    if not interpreter.is_file():
        return False
    try:
        output = subprocess.check_output([str(interpreter), "-c", INSPECT, *PACKAGES], stderr=subprocess.DEVNULL)
        version, installed = json.loads(output)
        return version in ([3, 11], [3, 12]) and installed == PACKAGES
    except (OSError, subprocess.CalledProcessError, ValueError):
        return False


def interpreter(allow_install):
    if os.environ.get("A100_VLLM_PYTHON"):
        selected = Path(os.environ["A100_VLLM_PYTHON"]).expanduser().absolute()
        if compatible(selected):
            return selected
        raise SystemExit("A100_VLLM_PYTHON 指定的解释器与原 vLLM 版本不符。")
    candidates = [Path(sys.executable)]
    roots = [WORK, HANDOFF / ".runtime", HANDOFF / "a100-rerun" / ".runtime",
             HANDOFF / "a100-runner" / ".runtime", ROOT / ".runtime"]
    if os.environ.get("A100_WORK"):
        roots.insert(0, Path(os.environ["A100_WORK"]).expanduser())
    if os.environ.get("A100_OLD_RUNNER"):
        roots.insert(0, Path(os.environ["A100_OLD_RUNNER"]).expanduser() / ".runtime")
    for folder in roots:
        candidates.extend(sorted(folder.glob("env-vllm-3*/bin/python")))
    for candidate in candidates:
        if compatible(candidate):
            return candidate.absolute()
    if not allow_install:
        raise SystemExit("找不到旧 vLLM 环境。将脚本放在 a100-runner 旁，或设置 A100_VLLM_PYTHON 指向上次的环境。第一次安装可运行 prepare。")
    minor = sys.version_info.minor
    env = WORK / f"env-vllm-3{minor}"
    py = env / "bin/python"
    if not py.is_file():
        subprocess.check_call([sys.executable, "-m", "venv", str(env)])
    subprocess.check_call([str(py), "-m", "pip", "install", "--disable-pip-version-check",
                           "--no-cache-dir", "--retries", "3", "-r", str(ROOT / f"locks/vllm-{minor}.txt")])
    if not compatible(py):
        raise SystemExit("安装后版本未通过检查，请查看 pip 输出。")
    return py


def main():
    args = sys.argv[1:]
    command = args[0] if args and not args[0].startswith("-") else "run"
    if sys.flags.optimize:
        raise SystemExit("请关闭 PYTHONOPTIMIZE，以启用逐题核对。")
    os.environ.setdefault("RERUN14_OUT", str(HANDOFF / "results-14b"))
    os.environ["RERUN14_OUT"] = str(Path(os.environ["RERUN14_OUT"]).expanduser().resolve())
    if command in ("run", "prepare") and not any(v in args for v in ("--help", "-h")):
        if platform.system() != "Linux":
            raise SystemExit("A100 计时和环境安装需要 Linux。离线自检可运行 check。")
        work_tmp = Path(os.environ.get("RERUN_TMPDIR", str(WORK / "tmp"))).expanduser().resolve()
        work_tmp.mkdir(parents=True, exist_ok=True)
        os.environ["TMPDIR"] = str(work_tmp)
        py = interpreter(command == "prepare")
        if command == "prepare":
            if len(args) != 1:
                raise SystemExit("prepare 无需额外参数。")
            os.execv(str(py), [str(py), "-u", str(ROOT / "models.py"), "q14"])
        visible = os.environ.get("CUDA_VISIBLE_DEVICES", "0").split(",")[0].strip()
        if not visible or visible == "-1":
            raise SystemExit("当前没有已分配的可见 GPU。请在 A100 作业节点运行。")
        os.environ["CUDA_VISIBLE_DEVICES"] = visible
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    else:
        py = Path(sys.executable)
    if not args or args[0].startswith("--session"):
        args = ["run", *args]
    os.execv(str(py), [str(py), "-u", str(ROOT / "runner.py"), *args])


if __name__ == "__main__":
    main()
