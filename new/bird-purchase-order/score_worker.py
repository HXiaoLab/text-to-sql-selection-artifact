"""Score only the sealed union purchase list on the authorized GradeSQL-Spider 7B worker.

Run from the job-local directory with GRADE_BASE pointing at the pinned base.
The frozen loader, scalar, fidelity, screen and execution modules as well as the
publisher source must be present. Private input text is never written to a receipt.
"""
import argparse
import contextlib
import gc
import hashlib
import importlib.metadata
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import struct
import tempfile
import threading
import time


N = 1534
MAX_KEYS = 12272
MAX_RETRIES = 16
MAX_GPU = 24 * 3600
MAX_COMBINED = 36 * 3600
BASE_SHA = "dbdd444b3233a3decb600547c8d3cda0e0118c7cfe8085b68a05c519b0e80b01"
PUBLISHER_SHA = "c290ce1e723c06b98d87f69c2900e8a67e8c26629963e032db490fcab9305137"
SMALL_FILES = {
    "added_tokens.json": "482ced4679301bf287ebb310bdd1790eb4514232",
    "config.json": "68202d1901f108df78a4e2645c3c3531d13de3ab",
    "generation_config.json": "5219873d2fe76d283bd9e0f9ba155375506be003",
    "merges.txt": "31349551d90c7606f325fe0f11bbb8bd5fa0d7c7",
    "special_tokens_map.json": "ac23c0aaa2434523c494330aeb79c58395378103",
    "tokenizer.json": "9c5ae00e602b8860cbd784ba82a8aa14e8feecec692e7076590d014d7b7fdafa",
    "tokenizer_config.json": "8adf747ccaf85ff9587338cee6ed6be027b98210",
    "vocab.json": "4783fe10ac3adce15ac8f358ef5462739852c569",
}
PINS = {
    "weights/adapter/adapter_model.safetensors": "18464fc6679d9a52a5f6a0252ead20e9f613a7947f60b2f2dabf65e64980c636",
    "weights/adapter/adapter_config.json": "50e21e1921cd6ae2a487522ff20bf355b02590d4782105a96740acedff331644",
    "loader.py": "a1ec3d80fd83db1db0e9bee3a02de58d43a5431e11308ca1f0ec89cdc234749a",
    "native_scalar.py": "6c22300fb4db22fc3f4e19e6e70d60fb7772294d2bb87681b93ec71c9b899ee1",
    "fidelity.py": "648308537425a0e2b8f19429ec65e30ebf6ec51681acbc1ecfb67a7344481e69",
    "screen.py": "36c12cb96d6b435b0a0c9398fc631286dd2ffda4158170bcbed513d704496eac",
    "execution.py": "2c30ee294ab2d2b4dd5b26d7958710090d216d153fd71dccc5dd95f3893d514b",
    "publisher.py": PUBLISHER_SHA,
}


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def atomic(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8", newline="\n") as f:
            json.dump(obj, f, sort_keys=True, allow_nan=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        # Windows readers (including external telemetry or security software) can
        # temporarily open a destination without FILE_SHARE_DELETE. Keep the same
        # flushed payload and retry replacement without repeating any model call.
        deadline = time.monotonic() + 20
        while True:
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if os.name != "nt" or time.monotonic() >= deadline:
                    raise
                time.sleep(0.1)
    finally:
        Path(tmp).unlink(missing_ok=True)


def read(path):
    return json.loads(Path(path).read_bytes())


@contextlib.contextmanager
def exclusive():
    # Lock is released by the operating system if the worker exits unexpectedly.
    with Path("worker.lock").open("a+b") as f:
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class ActiveTime:
    """Charge a short forward reservation, so crashes cannot undercount active compute."""

    def __init__(self, capture):
        assert math.isfinite(capture) and capture >= 0
        self.capture = capture
        root = Path("score-clock")
        root.mkdir(exist_ok=True)
        past = sorted(root.glob("*.json"))
        self.prior = sum(read(p)["charged_seconds"] for p in past)
        self.limit = min(MAX_GPU, MAX_COMBINED - capture)
        self.left = self.limit - self.prior
        if self.left <= 0:
            raise RuntimeError("Active time cap exhausted")
        self.dest = root / f"{len(past)+1:05d}.json"
        self.stop = threading.Event()

    def elapsed(self):
        return time.monotonic() - self.start

    def record(self, ended=False):
        t = self.elapsed()
        charged = min(self.left, t if ended else t + 10)
        atomic(self.dest, dict(charged_seconds=charged, ended=ended, elapsed_seconds=t,
                               capture_active_seconds=self.capture))

    def watch(self):
        try:
            while not self.stop.wait(max(0, min(5, self.left - self.elapsed()))):
                if self.elapsed() >= self.left:
                    self.record(ended=True)
                    os._exit(75)
                self.record()
        except BaseException:
            os._exit(76)

    def __enter__(self):
        self.start = time.monotonic()
        self.record()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()
        self.record(ended=True)


def checked_files(base):
    manifest = {}
    for name, wanted in PINS.items():
        got = digest(name)
        assert got == wanted, name
        manifest[name] = got
    assert digest(base / "model.safetensors") == BASE_SHA
    manifest["base/model.safetensors"] = BASE_SHA
    for name, wanted in SMALL_FILES.items():
        raw = (base / name).read_bytes()
        if len(wanted) == 40:
            got = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        else:
            got = hashlib.sha256(raw).hexdigest()
        assert got == wanted, name
        manifest["base/" + name] = got
    return manifest


def leading(row):
    slots = row["slots"]
    assert len(slots) == 8
    tier = max(s["tier"] for s in slots)
    by_key = {}
    for s in slots:
        if s["tier"] == tier:
            by_key.setdefault(s["key"], s)
    return tier, list(by_key.values())


def triggers(row, tier, reps):
    for guard in (False, True):
        labels = []
        for slot in reps:
            tid = slot["text"]
            if tier == 0 or (guard and not row["executions"][tid]["conservative"]):
                labels.append(("text", tid))
            else:
                labels.append(("result", slot["result"]))
        if len(labels) >= 3 and sum(v != labels[0] for v in labels) == 1:
            return True
    return False


def validate_plan(rows, buys):
    assert [r["q"] for r in rows] == list(range(N))
    by_q = {r["q"]: r for r in rows}
    union = []
    for r in rows:
        tier, reps = leading(r)
        if triggers(r, tier, reps):
            union.append(r["q"])
    assert [b["q"] for b in buys] == union
    expected = {}
    for b in buys:
        q = b["q"]
        r = by_q[q]
        _, reps = leading(r)
        assert [k["key"] for k in b["keys"]] == [s["key"] for s in reps]
        for k, s in zip(b["keys"], reps, strict=True):
            assert isinstance(k["key"], int) and 0 <= k["key"] < 8
            assert k["tokens"] > 0 and len(k["hash"]) == 64
            # The sealed acquisition text is the earliest original occurrence
            # of the token key, even if its earliest leading-tier slot is later.
            first_slot = next(slot for slot in r["slots"] if slot["key"] == k["key"])
            assert hashlib.sha256(k["sql"].encode()).hexdigest() == r["executions"][first_slot["text"]]["sql_hash"]
            sealed = next(v for v in r["inputs"] if v["key"] == k["key"])
            assert (sealed["hash"], sealed["tokens"]) == (k["hash"], k["tokens"])
            expected[("scalar", q, k["key"])] = k["hash"]
    assert len(expected) <= MAX_KEYS
    if buys:
        for b in (buys[0], buys[-1]):
            k = b["keys"][0]
            expected[("publisher", b["q"], k["key"])] = k["hash"]
    return expected


class AttemptLog:
    """A durable intent precedes every physical call, then one atomic completion replaces it."""

    def __init__(self, expected):
        self.expected = expected
        self.root = Path("score-attempts")
        self.root.mkdir(exist_ok=True)
        self.history = []
        self.started = set()
        self.done = {}
        for path in sorted(self.root.glob("*.json")):
            rec = read(path)
            assert path.name == f"{len(self.history)+1:05d}.json"
            key = (rec["kind"], rec["q"], rec["key"])
            assert rec["hash"] == expected[key] and key not in self.done
            self.history.append(rec)
            self.started.add(key)
            if rec["status"] == "completed":
                self.done[key] = rec["value"]
        assert len(self.history) - len(self.started) <= MAX_RETRIES

    def run(self, kind, q, k, func):
        key = (kind, q, k["key"])
        assert self.expected[key] == k["hash"]
        if key in self.done:
            return self.done[key]
        retries = len(self.history) - len(self.started) + int(key in self.started)
        if retries > MAX_RETRIES or len(self.history) >= len(self.expected) + MAX_RETRIES:
            raise RuntimeError("Physical attempt cap exhausted")
        num = len(self.history) + 1
        path = self.root / f"{num:05d}.json"
        assert not path.exists()
        rec = dict(attempt=num, kind=kind, q=q, key=k["key"], hash=k["hash"], status="started")
        atomic(path, rec)
        self.history.append(rec)
        self.started.add(key)
        start = time.monotonic()
        try:
            value = func()
        except BaseException as error:
            rec.update(status="failed", error_type=type(error).__name__, wall_seconds=time.monotonic()-start)
            atomic(path, rec)
            raise
        rec.update(status="completed", value=value, wall_seconds=time.monotonic()-start)
        atomic(path, rec)
        self.done[key] = value
        return value


def native_rank(row, scores, publisher, config):
    slots = row["slots"]
    tier, _ = leading(row)
    recorded = max((i for i, s in enumerate(slots) if s["tier"] == tier),
                   key=lambda i: (scores[slots[i]["key"]], -i))
    # The publisher asks for all slot scores, then ranks only within its top
    # tier. Both worst-case assignments to unmeasured lower tiers give the
    # same original-slot winner. Neither assignment incurs a model call.
    native = []
    for fill in (0, 1):
        def execute(i, db, timeout):
            return {"score": slots[i]["tier"] / 2, "data": []}

        def score_slots(problem, question, queries, *unused):
            return [scores[slots[i]["key"]] if slots[i]["tier"] == tier else fill for i in queries]

        rank = publisher("double_ranking_queries", dict(Config=config, execute_query=execute, score_orm=score_slots))
        native.append(rank(list(range(len(slots))), row["family"], "", "", None, None, row["q"]))
    assert native == [recorded, recorded]
    return dict(q=row["q"], original_winner=recorded, native_lower_zero=native[0],
                native_lower_one=native[1], matched=True)


def run(clock):
    rows = read("capture.json")
    buys = read("purchases.json")
    expected = validate_plan(rows, buys)
    receipt = dict(capture_sha256=digest("capture.json"), purchases_sha256=digest("purchases.json"),
                   base_sha256=BASE_SHA, adapter_sha256=PINS["weights/adapter/adapter_model.safetensors"],
                   publisher_sha256=PUBLISHER_SHA, capture_seconds=clock.capture)
    source_seal = read("capture-stage.json")
    assert receipt["capture_sha256"] == source_seal["capture_sha256"]
    assert receipt["purchases_sha256"] == source_seal["purchases_sha256"]
    assert receipt["capture_seconds"] >= source_seal["active_seconds"]
    seal = Path("acquisition-seal.json")
    if seal.exists():
        assert read(seal) == receipt
    else:
        assert not list(Path("score-attempts").glob("*.json"))
        atomic(seal, receipt)
    attempts = AttemptLog(expected)
    from fidelity import publisher, Config
    import torch
    from loader import load
    from native_scalar import score
    from transformers import AutoTokenizer
    setup = time.monotonic()
    base = Path(os.environ["GRADE_BASE"])
    pins = checked_files(base)
    tok = AutoTokenizer.from_pretrained(base, local_files_only=True)
    yes, no = [tok.convert_tokens_to_ids(t) for t in ("ĠYes", "ĠNo")]
    assert yes != no and tok.unk_token_id not in (yes, no)
    missing = set(expected) - set(attempts.done)
    model = None
    env = Path("environment.json")
    if missing:
        model, placement = load()
        assert model.dtype == torch.float16
        atomic(env, dict(parameters=model.num_parameters(), dtype=str(model.dtype), placement=placement,
                         pins=pins, setup_seconds=time.monotonic()-setup, sqlite=sqlite3.sqlite_version,
                         cuda=torch.version.cuda, device=torch.cuda.get_device_name(),
                         versions={p: importlib.metadata.version(p) for p in
                                   ("torch", "transformers", "peft", "accelerate", "safetensors", "tokenizers")},
                         decoding=model.generation_config.to_diff_dict()))
    elif not env.exists():
        assert not expected
        atomic(env, dict(pins=pins, no_union_purchases=True))
    pubscore = publisher("extract_yes_no_logits", dict(torch=torch, gc=gc))
    output, checks, decisions = [], [], []
    scalar_count = sum(kind == "scalar" for kind, _, _ in expected)

    def progress():
        atomic("progress.json", dict(arrivals_completed=len(output), union_arrivals=len(buys),
             acquired_scores=sum(key[0] == "scalar" for key in attempts.done), total_scores=scalar_count,
             fidelity_scores=sum(key[0] == "publisher" for key in attempts.done),
             started_attempts=len(attempts.history), retried_attempts=len(attempts.history)-len(attempts.started),
             score_active_seconds=clock.prior+clock.elapsed(), capture_active_seconds=clock.capture))

    progress()
    for b in buys:
        q = b["q"]
        results = []
        for k in b["keys"]:
            problem = b["problem"]
            prompt = f"Question: {problem}\n{b['schema']}\n{problem}\nSQL: {k['sql']}\nIs the SQL correct?"
            inputs = tok(prompt, return_tensors="pt")
            ids = inputs.input_ids[0].tolist()
            dig = hashlib.sha256(struct.pack(f"<{len(ids)}I", *ids)).hexdigest()
            assert dig == k["hash"] and len(ids) == k["tokens"]
            seed = int(dig[:8], 16) % 2147483647

            def scalar():
                value, pos, count, secs = score(model, inputs.to("cuda"), yes, no, seed)
                assert math.isfinite(value) and 0 <= value <= 1 and 0 <= pos <= count <= 10
                return dict(key=k["key"], hash=dig, tokens=len(ids), score=value,
                            decision_position=pos, decoded_length=count, seconds=secs, seed=seed)

            v = attempts.run("scalar", q, k, scalar)
            results.append(v)
            if ("publisher", q, k["key"]) in expected:
                def check():
                    torch.manual_seed(seed)
                    torch.cuda.manual_seed_all(seed)
                    torch.cuda.synchronize()
                    start = time.monotonic()
                    text = io.StringIO()
                    with contextlib.redirect_stdout(text):
                        native = pubscore(prompt, model, tok, max_new_tokens=10)
                    torch.cuda.synchronize()
                    assert "[Error]" not in text.getvalue()
                    return dict(q=q, key=k["key"], hash=dig, native=native, recorded=v["score"],
                                matched=native == v["score"], seconds=time.monotonic()-start)

                checked = attempts.run("publisher", q, k, check)
                assert checked["matched"], "Native full-decoding scalar disagrees"
                checks.append(checked)
            progress()
        scores = {v["key"]: v["score"] for v in results}
        decisions.append(native_rank(rows[q], scores, publisher, Config))
        output.append(dict(q=q, verifications=results))
    assert set(attempts.done) == set(expected)
    atomic("scores.json", output)
    atomic("fidelity.json", dict(publisher_sha256=PUBLISHER_SHA, checks=checks, decisions=decisions))
    atomic("attempts.json", attempts.history)
    progress()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture-active-seconds", type=float)
    args = p.parse_args()
    seconds = args.capture_active_seconds
    if seconds is None:
        seconds = read("capture-stage.json")["active_seconds"]
    with exclusive(), ActiveTime(seconds) as clock:
        run(clock)


if __name__ == "__main__":
    main()
