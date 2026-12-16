"""Owned local vLLM lifecycle and measured completion client."""
import asyncio
from contextlib import contextmanager
import hashlib
import http.client
import importlib.metadata
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid

from panel import compact
from telemetry import sample_gpu

ALIAS = "bird-local-judge"
SEED = 20261204
now = time.perf_counter_ns


def outfile(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-" + uuid.uuid4().hex)
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def sha_file(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def model_identity(path):
    index = path / "model.safetensors.index.json"
    shards = (set(json.loads(index.read_bytes())["weight_map"].values())
              if index.exists() else {"model.safetensors"})
    files = shards | {p.name for p in path.glob("*.json")} | {
        p.name for p in path.iterdir() if p.name in ("merges.txt", "tokenizer.model", "chat_template.jinja")}
    result = {}
    for i, p in enumerate(sorted(files), 1):
        result[p] = sha_file(path / p)
        print(f"[pairwise] model file checksums {i}/{len(files)} {p}", flush=True)
    return result


def validate_machine():
    import torch
    versions = {p: importlib.metadata.version(p) for p in ("vllm", "torch", "transformers")}
    if versions["vllm"] != "0.11.1":
        raise RuntimeError(f"expected vLLM 0.11.1, found {versions['vllm']}")
    if torch.cuda.device_count() != 1 or not torch.cuda.is_bf16_supported():
        raise RuntimeError("allocate one BF16 A100 via CUDA_VISIBLE_DEVICES")
    dev = torch.cuda.get_device_properties(0)
    if "A100" not in dev.name or "MIG" in dev.name or dev.total_memory < 38_000_000_000:
        raise RuntimeError(f"expected a full A100, received {dev.name}, {dev.total_memory} bytes")
    return dict(software=versions, name=dev.name, vram=dev.total_memory,
                cuda=torch.version.cuda, python=sys.version, visible=os.environ.get("CUDA_VISIBLE_DEVICES"))


class Client:
    def __init__(self, port, token_ids, cache):
        self.port = port
        self.token_ids = token_ids
        self.cache = cache
        self.local = threading.local()

    def _http(self, method, path, data=None):
        conn = getattr(self.local, "conn", None)
        # Recycle idle transports before a submission. Never replay a sent request.
        if conn is not None and time.monotonic()-self.local.last > 3.:
            conn.close()
            conn = None
        if conn is None:
            conn = self.local.conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=180)
        try:
            conn.request(method, path, body=data, headers={"Content-Type": "application/json"})
            resp = conn.getresponse()
            raw = resp.read()
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status}: {raw.decode(errors='replace')[:800]}")
            self.local.last=time.monotonic()
            return raw
        except Exception:
            conn.close()
            self.local.conn = None
            raise

    async def metrics(self, path):
        raw = await asyncio.to_thread(self._http, "GET", "/metrics")
        path.write_bytes(raw)

    async def ask(self, prompts, salt):
        req = dict(model=ALIAS, prompt=prompts if len(prompts) > 1 else prompts[0], max_tokens=1,
                   n=1, temperature=0, seed=SEED, add_special_tokens=False, allowed_token_ids=self.token_ids)
        if self.cache:
            req["cache_salt"] = salt
        body = compact(req).encode()

        def send():
            start = now()
            raw = self._http("POST", "/v1/completions", body)
            return start, now(), json.loads(raw)
        issue = now()
        start, finish, result = await asyncio.to_thread(send)
        choices = sorted(result["choices"], key=lambda c: c["index"])
        labels = [c["text"] for c in choices]
        usage = result["usage"]
        if ([c["index"] for c in choices] != list(range(len(prompts))) or
                any(s not in ("A", "B") for s in labels) or usage["completion_tokens"] != len(prompts) or
                usage["prompt_tokens"] < len(prompts) or result["model"] != ALIAS):
            raise ValueError(f"invalid one-token response: {result!r}")
        return dict(issue_ns=issue, http_start_ns=start, http_done_ns=finish, client_observed_ns=now(),
                    response_id=result["id"], usage=usage, labels=labels,
                    finish_reasons=[c.get("finish_reason") for c in choices])


def owned_processes(owner):
    tag = ("BIRD_PAIRWISE_SESSION=" + owner).encode()
    found = set()
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid == os.getuid() and tag in (proc / "environ").read_bytes().split(b"\0"):
                found.add(int(proc.name))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return found


def reclaim_interrupted_servers(output):
    # The output lock excludes another controller. Match each process to the random
    # environment token from this output before cleanup after e.g. scheduler KILL.
    for marker in (output / "sessions").glob("*/ownership.json"):
        if (marker.parent / "stopped.json").exists():
            continue
        owner = json.loads(marker.read_bytes())["owner"]
        if len(owner) != 32 or any(c not in "0123456789abcdef" for c in owner):
            raise ValueError("invalid server ownership token")
        for sig, timeout in ((signal.SIGTERM, 15), (signal.SIGKILL, 3)):
            for pid in owned_processes(owner):
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass
            deadline = time.monotonic() + timeout
            while owned_processes(owner) and time.monotonic() < deadline:
                time.sleep(.2)
        if owned_processes(owner):
            raise RuntimeError("owned vLLM processes survived shutdown")
        outfile(marker.parent / "stopped.json", dict(reconciled=True, utc_ns=time.time_ns()))


@contextmanager
def owned_server(model, cache, session, token_ids):
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    cmd = [sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--model", str(model),
           "--served-model-name", ALIAS, "--host", "127.0.0.1", "--port", str(port),
           "--dtype", "bfloat16", "--tensor-parallel-size", "1", "--seed", str(SEED),
           "--gpu-memory-utilization", "0.90", "--max-model-len", "8192", "--max-num-seqs", "64",
           "--generation-config", "vllm", "--enable-prefix-caching" if cache else "--no-enable-prefix-caching",
           "--disable-uvicorn-access-log"]
    session.mkdir(parents=True, exist_ok=True)
    outfile(session / "launch.json", dict(argv=cmd, utc_ns=time.time_ns(), monotonic_ns=now()))
    with (session / "server.log").open("ab", buffering=0) as log:
        owner = uuid.uuid4().hex
        outfile(session / "ownership.json", dict(owner=owner))
        env = {**os.environ, "BIRD_PAIRWISE_SESSION": owner, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "VLLM_USE_V1": "1",
               "VLLM_NO_USAGE_STATS": "1"}
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=env)
        client = Client(port, token_ids, cache)
        try:
            deadline = time.monotonic() + 1200
            last_update = 0.0
            while proc.poll() is None and time.monotonic() < deadline:
                if time.monotonic() - last_update > 15:
                    print(f"[pairwise] waiting for vLLM readiness, cache={cache}, log={session / 'server.log'}", flush=True)
                    last_update = time.monotonic()
                try:
                    resp = json.loads(client._http("GET", "/v1/models"))
                    if any(r["id"] == ALIAS for r in resp["data"]):
                        break
                except (OSError, RuntimeError, http.client.HTTPException):
                    pass
                time.sleep(1)
            else:
                raise RuntimeError(f"vLLM failed to start; see {session / 'server.log'}")
            with sample_gpu(session, owned_processes(owner)):
                yield client
        finally:
            # This process group was created exclusively for this endpoint.
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=45)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            # An abruptly exited API parent may leave a child in its group.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            if not owned_processes(owner):
                outfile(session / "stopped.json", dict(reconciled=False, utc_ns=time.time_ns()))
            else:
                reclaim_interrupted_servers(session.parent.parent)
