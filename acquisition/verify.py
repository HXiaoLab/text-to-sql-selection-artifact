"""Check reconstructed private inputs, run CPU fixtures and bind a fresh run manifest."""
import argparse
from hashlib import file_digest, sha256
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
A, B = ROOT / "a100-runner", ROOT / "a100-rerun"


def digest(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def call(*cmd, cwd):
    subprocess.run([sys.executable, "-B", *map(str, cmd)], cwd=cwd, check=True)


def check():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, help="also cross-check the public Copeland and knockout inputs")
    artifact = parser.parse_args().artifact
    if artifact:
        pools = json.load(gzip.open(artifact / "a100/judges/pools.json.gz"))
        refs = json.load(gzip.open(B / "references.json.gz"))
        panel = json.load(gzip.open(B / "panel.json.gz"))["questions"]
        assert {str(q["id"]) for q in panel} == set(pools)
        for row in panel:
            q = str(row["id"])
            assert pools[q]["labels"] == row["labels"]
            for m in ("7","14","32"):
                assert pools[q]["judgments"][m] == [refs[m][o][q] for o in ("canonical","reverse")]
        print("Matched the public labels and 6,774 archived judgments.", flush=True)
    if not __debug__:
        raise RuntimeError("Enable Python assertions")
    os.environ.setdefault("A100_BIRD_DB", str(ROOT / "source/db"))
    for file, pin in json.loads((ROOT / "input-pins.json").read_text()).items():
        if sha256(gzip.decompress((ROOT / file).read_bytes())).hexdigest() != pin:
            raise ValueError("Unexpected private input " + file)
    # Bind the reconstituted byte streams including their local gzip headers.
    files = sorted([*B.glob("*.py"), *B.glob("grade/*.py"), *B.glob("locks/*.txt"),
                    B/"panel.json.gz", B/"grade/inputs.json.gz",
                    B/"references.json.gz", B/"models.json"])
    raw = json.dumps({str(p.relative_to(B)): digest(p) for p in files}, indent=2) + "\n"
    manifest = B/"SHA256SUMS.json"
    if manifest.exists() and manifest.read_text() != raw:
        raise ValueError("Reconstruction differs from the existing manifest. Use a new private workspace.")
    manifest.write_text(raw)
    call("controls/run.py", "--self-test", cwd=A)
    call("engines/assets.py", cwd=A)
    call("-c", "import run, services, generation, vllm_backend, tempfile; "
         "assert services.indices_by_text([0,1,0])=={0:[0,2],1:[1]}; "
         "from inputs import panel; tmp=tempfile.TemporaryDirectory(); "
         "ctx=panel('batch','full',tmp.name); rows,dbs,images,tokens=ctx.__enter__(); "
         "assert len(rows)==100 and len(dbs)==19; ctx.__exit__(None,None,None); tmp.cleanup()", cwd=A/"lever")
    call("-c", "from full_lever import inputs; assert len(inputs())==1032", cwd=A/"controls")
    with tempfile.TemporaryDirectory() as tmp:
        call("grade/grade.py", "check", Path(tmp), cwd=B)
    call("run.py", "check", cwd=B)
    with tempfile.TemporaryDirectory() as tmp:
        call("matrices.py", "--fixture", "--output", Path(tmp)/"frozen", cwd=B)
        call("matrices.py", "--fixture", "--output", Path(tmp)/"frozen", cwd=B)
    print("Verified control inputs, engine images, BIRD prompts, frozen matrices and CPU fixtures.")


if __name__ == "__main__":
    check()
