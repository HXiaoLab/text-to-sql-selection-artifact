"""Stream the official BF16 base and native LoRA deltas one tensor at a time into CUDA/disk."""

import gc
import json
import os
import struct
from pathlib import Path

import torch
from accelerate import dispatch_model, infer_auto_device_map, init_empty_weights
from accelerate.utils import offload_weight, set_module_tensor_to_device
from safetensors.torch import load_file
from transformers import AutoConfig, AutoModelForCausalLM, GenerationConfig


def load(src, adir, scratch):
    torch.set_num_threads(min(6, os.cpu_count() or 1))
    src = Path(src)
    adir = Path(adir)
    ad = load_file(str(adir / "adapter_model.safetensors"))
    ac = json.loads((adir / "adapter_config.json").read_bytes())
    assert ac["bias"] == "none" and not ac.get("use_rslora") and not ac.get("use_dora")
    scaling = ac["lora_alpha"] / ac["r"]
    print("read adapter", flush=True)
    cfg = AutoConfig.from_pretrained(src)
    with init_empty_weights(include_buffers=False):
        m = AutoModelForCausalLM.from_config(cfg, torch_dtype=torch.float16)
    print("created meta model", flush=True)
    m.generation_config = GenerationConfig.from_pretrained(src)
    free, _ = torch.cuda.mem_get_info()
    cap = int(free) - (1900 << 20)
    mp = infer_auto_device_map(
        m,
        max_memory={0: cap, "cpu": "64GiB"},
        no_split_module_classes=["Qwen2DecoderLayer"],
        dtype=torch.float16,
    )
    mp = {name: ("disk" if d == "cpu" else d) for name, d in mp.items()}
    assert 0 in mp.values()
    print("CUDA weight budget", cap, "device partitions", len(mp), flush=True)
    off = Path(scratch)
    off.mkdir(exist_ok=True)
    idx = {}
    count = 0
    merged = 0
    checked = set()
    with (src / "model.safetensors").open("rb") as f:
        sz = struct.unpack("<Q", f.read(8))[0]
        layout = json.loads(f.read(sz))
        base = 8 + sz
        for name, spec in layout.items():
            if name == "__metadata__":
                continue
            assert spec["dtype"] == "BF16"
            start, end = spec["data_offsets"]
            f.seek(base + start)
            buf = bytearray(end - start)
            assert f.readinto(buf) == len(buf)
            t = torch.frombuffer(buf, dtype=torch.bfloat16).view(spec["shape"]).to(torch.float16)
            a = "base_model.model." + name.removesuffix(".weight") + ".lora_A.weight"
            b = a.replace(".lora_A.weight", ".lora_B.weight")
            if a in ad:
                delta = ad[b].float() @ ad[a].float()
                delta.mul_(scaling)
                if merged in (0, 50, 100):
                    from peft.tuners.lora.layer import Linear

                    layer = torch.nn.Linear(
                        t.shape[1], t.shape[0], bias=False, device="meta", dtype=t.dtype
                    )
                    layer.weight = torch.nn.Parameter(t.clone(), requires_grad=False)
                    lora = Linear(
                        layer,
                        "default",
                        r=ac["r"],
                        lora_alpha=ac["lora_alpha"],
                        lora_dropout=0.0,
                        init_lora_weights=False,
                    )
                    lora.lora_A["default"].weight = torch.nn.Parameter(
                        ad[a].float(), requires_grad=False
                    )
                    lora.lora_B["default"].weight = torch.nn.Parameter(
                        ad[b].float(), requires_grad=False
                    )
                    lora.merge()
                    t.add_(delta)
                    assert torch.equal(lora.base_layer.weight, t)
                    del lora, layer
                else:
                    t.add_(delta)
                del delta
                checked.update([a, b])
                merged += 1
            owner = max(
                (k for k in mp if k == "" or name.startswith(k + ".") or name == k), key=len
            )
            d = mp[owner]
            if d == "disk":
                offload_weight(t, name, str(off), idx)
            else:
                set_module_tensor_to_device(m, name, "cuda:0", value=t)
            del t, buf
            count += 1
            if count == 1 or count % 40 == 0:
                print("FP16 tensors staged", count, flush=True)
    assert set(ad) == checked
    gc.collect()
    assert merged == len(ad) // 2
    m = dispatch_model(m, device_map=mp, offload_dir=str(off), offload_index=idx).eval()
    torch.cuda.synchronize()
    return m, mp
