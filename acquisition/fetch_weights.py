"""Download only pinned public model files into a private, dedicated directory."""

import argparse
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest, sha1
from pathlib import Path


def verify(p, row):
    if p.is_symlink() or not p.is_file() or p.stat().st_size != row["size"]:
        return False
    if "sha256" in row:
        with p.open("rb") as f:
            return file_digest(f, "sha256").hexdigest() == row["sha256"]
    return sha1(f"blob {row['size']}\0".encode() + p.read_bytes()).hexdigest() == row["blob"]


def get(root, meta, name):
    row = meta["files"][name]
    if Path(name).name != name or not name.endswith((".safetensors", ".json", ".txt")):
        raise ValueError("Unexpected weight path")
    p = root / name
    partial = p.with_suffix(p.suffix + ".part")
    if p.is_symlink() or partial.is_symlink():
        raise ValueError("Refusing linked weight path")
    if verify(p, row):
        return
    if p.exists():
        raise ValueError("Previously installed file differs: " + name)
    url = "https://huggingface.co/{}/resolve/{}/{}".format(meta["id"], meta["revision"], name)
    for attempt in range(4):
        if not partial.exists() or partial.stat().st_size < row["size"]:
            subprocess.run(
                [
                    "curl",
                    "-q",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--connect-timeout",
                    "15",
                    "--speed-limit",
                    "1024",
                    "--speed-time",
                    "60",
                    "-fsSL",
                    "-C",
                    "-",
                    "-o",
                    str(partial),
                    url,
                ],
                check=False,
            )
        if verify(partial, row):
            partial.replace(p)
            print("verified", name, row["size"], flush=True)
            return
        if partial.exists() and partial.stat().st_size >= row["size"]:
            partial.unlink()
        time.sleep(2**attempt)
    raise RuntimeError("Weight download did not verify: " + name)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "key", choices=sorted(json.loads(Path(__file__).with_name("models.json").read_text()))
    )
    ap.add_argument("dest", type=Path)
    args = ap.parse_args()
    meta = json.loads(Path(__file__).with_name("models.json").read_text())[args.key]
    root = args.dest
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.is_symlink():
        raise ValueError("Expected an owned directory")
    with ThreadPoolExecutor(3) as pool:
        list(
            pool.map(
                lambda x: get(root, meta, x),
                sorted(meta["files"], key=lambda k: meta["files"][k]["size"]),
            )
        )
    print("OK", meta["id"], meta["revision"], flush=True)
