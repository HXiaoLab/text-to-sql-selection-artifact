"""Verify and materialize the registered Spider/BIRD inputs for the isolated engine runs."""
import argparse
from contextlib import contextmanager
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
POOL_SHA = "20489625084760e59cf40e2d8ebbef3f980765e11278eb8a8e907681f394caa5"
SPIDER_ARCHIVE = HERE.parent / "lever/data/spider-panel.zip"


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def packed(data):
    return json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def decoded(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf8") as source:
        return json.load(source)


def write_record(path, value):
    data = packed(value)
    if path.suffix == ".gz":
        data = gzip.compress(data, mtime=0)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    Path(stream.name).replace(path)


def bird_data():
    raw = gzip.decompress((DATA / "bird-pools.json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != POOL_SHA:
        raise ValueError("BIRD candidate/token pool checksum mismatch")
    pools = json.loads(raw)
    pins = decoded(DATA / "bird-images.json")
    if len(pools) != 132 or sum(len(q["slots"]) for q in pools) != 660:
        raise ValueError("Unexpected registered BIRD panel")
    return pools, pins


def bird_image(name, pins):
    directory = Path(os.environ.get("A100_BIRD_DB", DATA / "db/bird"))
    path = directory / (name + ".sqlite")
    pin = pins[name]
    if not path.is_file():
        raise FileNotFoundError(f"Missing registered BIRD input {name}.sqlite. See the acquisition guide.")
    if path.stat().st_size != pin["bytes"] or digest(path) != pin["sha256"]:
        raise ValueError(f"BIRD source image mismatch: {name}")
    return path


def spider_inputs():
    reference = decoded(DATA / "spider-slots.json.gz")
    expected = {q["id"]: q for q in reference}
    with ZipFile(SPIDER_ARCHIVE) as archive:
        raw = archive.read("input.json")
        if hashlib.sha256(raw).hexdigest() != "b05d81efe58967cae2280c5fb9ce659a2469bf43169263c6f117e07d624ce256":
            raise ValueError("Spider question, candidate or execution preview payload changed")
        rows = json.loads(raw)
    if len(expected) != 100 or len(rows) != len(expected):
        raise ValueError("Incomplete Spider question panel")
    by_id = {q["id"]: q for q in rows}
    if set(expected) != set(by_id):
        raise ValueError("Spider question ID mismatch")
    requests = {}
    for qid, ref in expected.items():
        row = by_id[qid]
        if row["db"] != ref["db"] or len(ref["slots"]) != len(row["programs"]):
            raise ValueError(f"Spider slot inventory mismatch for {qid}")
        for program, slot in zip(row["programs"], ref["slots"]):
            if hashlib.sha256(program["code"].encode()).hexdigest() != slot["literal"]:
                raise ValueError(f"Spider SQL mismatch for {qid}")
        requests[qid] = row["db"], row["question"], row["programs"]
    return requests, expected


def spider_slots(requests, reference, tok):
    from native_helpers import prompt
    from policy import f32
    pools = []
    for qid, (name, question, programs) in requests.items():
        seqs = tok([prompt(question, p) for p in programs], truncation=True, max_length=512)["input_ids"]
        slots = []
        for seq, program, ref in zip(seqs, programs, reference[qid]["slots"], strict=True):
            prior = f32(program["gen_prob"])
            if hashlib.sha256(packed(seq)).hexdigest() != ref["token"] or prior != ref["prior"]:
                raise ValueError(f"LEVER Spider token or prior mismatch for {qid}")
            raw = program["exec_result"]
            preview = None if isinstance(raw, str) else hashlib.sha256(packed(raw)).hexdigest()
            slots.append(dict(sql=program["code"], token=seq, prior=prior, preview=preview))
        pools.append(dict(id=qid, db=name, slots=slots))
    return pools


@contextmanager
def spider_images(names):
    pins = decoded(DATA / "spider-images.json")
    with tempfile.TemporaryDirectory(prefix="a100-spider-") as tmp, ZipFile(SPIDER_ARCHIVE) as bundle:
        root = Path(tmp)
        for name in sorted(set(names)):
            target = root / (name + ".sqlite")
            with bundle.open("db/" + target.name) as source, target.open("xb") as sink:
                shutil.copyfileobj(source, sink, length=1024 * 1024)
            if digest(target) != pins[name]:
                raise ValueError(f"Spider source image mismatch: {name}")
        yield root


def provision_official(archive, dest):
    """Import BIRD dev.zip from the publisher; no network or path-based ZIP extraction."""
    if digest(archive) != "cdd6d19faeb45a23970b98d3ef6c40a87987c95459c2cf12076897a60cf5a630":
        raise ValueError("Expected publisher's dev_20240627 release archive")
    dest.mkdir(parents=True, exist_ok=True)
    _, pins = bird_data()
    with ZipFile(archive) as outer, tempfile.TemporaryFile() as staging:
        with outer.open("dev_20240627/dev_databases.zip") as stream:
            shutil.copyfileobj(stream, staging, 1 << 20)
        with ZipFile(staging) as inner:
            for db, spec in pins.items():
                target = dest / (db + ".sqlite")
                if target.exists():
                    if digest(target) != spec["sha256"]:
                        raise ValueError(f"Unrecognized existing file: {target.name}")
                    continue
                member = f"dev_databases/{db}/{db}.sqlite"
                with inner.open(member) as source, tempfile.NamedTemporaryFile(dir=dest, delete=False) as out:
                    staging_path = Path(out.name)
                    shutil.copyfileobj(source, out, 1 << 20)
                try:
                    if digest(staging_path) != spec["sha256"]:
                        raise ValueError(f"Unexpected publisher image: {db}")
                    staging_path.replace(target)
                finally:
                    staging_path.unlink(missing_ok=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bird-release", type=Path, help="Publisher's dev.zip")
    p.add_argument("--dest", type=Path, default=DATA / "db/bird")
    args = p.parse_args()
    if args.bird_release:
        provision_official(args.bird_release, args.dest)
    else:
        _, pins = bird_data()
        for db in pins:
            bird_image(db, pins)
        requests, _ = spider_inputs()
        with spider_images(request[0] for request in requests.values()):
            print("Verified 132 BIRD questions in 11 databases and 100 Spider questions in 19 databases")
