"""Pinned FP32 teacher-forced LEVER scorer, with one synchronized device queue."""
from hashlib import file_digest
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import sqlite3
from threading import Lock
from time import perf_counter_ns

os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
DATA = Path(__file__).resolve().parent / "data"
STATE_SHA = "702bf7547170b2f912e186f4ad9375ef1d6d06f6266fcbdd67f037a2734992bf"


def checksum(path):
    with path.open("rb") as handle:
        return file_digest(handle, "sha256").hexdigest()


class Scorer:
    def __init__(self, model_path):
        import torch
        from transformers import AutoTokenizer, T5ForConditionalGeneration
        self.torch = torch
        path = Path(model_path).resolve()
        files = json.loads((DATA / "model-files.json").read_text())
        for name, expected in {**files, "pytorch_model.bin": STATE_SHA}.items():
            if checksum(path / name) != expected:
                raise ValueError(f"Incorrect LEVER file {name}")
        if not torch.cuda.is_available() or "A100" not in torch.cuda.get_device_name(0):
            raise RuntimeError("The first visible CUDA device must be the assigned A100.")
        torch.set_num_threads(3)
        torch.use_deterministic_algorithms(True)
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.backends.cudnn.allow_tf32 = False
        self.lock = Lock()
        self.tokenizer_lock = Lock()
        started = perf_counter_ns()
        # Load only the four pinned tokenizer/config files, ignoring extra local tokenizer.jsons.
        from tempfile import TemporaryDirectory
        import shutil
        with TemporaryDirectory() as config:
            for name in files:
                shutil.copyfile(path / name, Path(config) / name)
            self.tok = AutoTokenizer.from_pretrained(config, use_fast=True, local_files_only=True)
        self.t5 = T5ForConditionalGeneration.from_pretrained(
            path, use_safetensors=False, local_files_only=True,
            dtype=torch.float32, attn_implementation="eager"
        ).eval().to("cuda:0")
        if [self.tok.encode(v, add_special_tokens=False) for v in ("no", "yes")] != [[150], [4273]]:
            raise ValueError("Unexpected LEVER binary decision token coordinates")
        with torch.inference_mode():
            warm = self.tok("Should this SQL answer be accepted?", return_tensors="pt").to("cuda:0")
            measured = self.one(warm.input_ids[0].tolist())
            reference = self.t5.generate(**warm, max_new_tokens=2, do_sample=False, num_beams=1,
                                         return_dict_in_generate=True, output_scores=True)
            expected = reference.scores[0][:, [150, 4273]].float().log_softmax(-1)[0, 1].item()
        if abs(expected - measured) >= .001:
            raise RuntimeError("LEVER binary logits disagree with greedy reference")
        self.environment = dict(
            device=torch.cuda.get_device_name(0), cuda=torch.version.cuda, torch=str(torch.__version__),
            capability=list(torch.cuda.get_device_capability(0)), sqlite=sqlite3.sqlite_version,
            device_bytes=torch.cuda.get_device_properties(0).total_memory,
            python=platform.python_version(), checkpoint_sha256=STATE_SHA, no_yes_tokens=[150, 4273],
            dtype="float32", tf32=False, autocast=False, deterministic=True, max_input_tokens=512,
            warmup_delta=abs(expected - measured), load_and_warmup_ns=perf_counter_ns()-started,
            libraries={k:version(k) for k in ("transformers","tokenizers","pandas","numpy","sentencepiece","protobuf")}
        )

    def score(self, seqs):
        torch = self.torch
        waiting = perf_counter_ns()
        with self.lock, torch.inference_mode(), torch.autocast(device_type="cuda", enabled=False):
            started = perf_counter_ns()
            width = max(map(len, seqs))
            ids = torch.tensor([tuple(s) + (0,) * (width-len(s)) for s in seqs],
                               dtype=torch.long, device="cuda:0")
            mask = torch.tensor([[1]*len(s) + [0]*(width-len(s)) for s in seqs],
                                dtype=torch.long, device="cuda:0")
            starts = torch.zeros((len(seqs), 1), dtype=torch.long, device="cuda:0")
            logits = self.t5(input_ids=ids, attention_mask=mask, decoder_input_ids=starts,
                             use_cache=False).logits[:, 0, [150, 4273]]
            values = logits.float().log_softmax(-1)[:, 1].tolist()
            torch.cuda.synchronize(0)
            ended = perf_counter_ns()
        if any(not math.isfinite(x) or x > 0 for x in values):
            raise ValueError("Invalid binary verifier log probabilities")
        return values, ended-started, started-waiting, width*len(seqs)-sum(map(len, seqs))

    def one(self, ids):
        return self.score([ids])[0][0]
