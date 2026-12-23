"""One constrained A/B decision per forward pass. No generated reasoning chain."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
MODELS = json.loads((ROOT / "models.json").read_text())
PACKS = json.loads((ROOT / "packs.json").read_text())
PACKS["original"] = json.loads((ROOT / "original.json").read_text())


def read_pack(path):
    name = {"original": "original", "fit": "fit", "qwen": "dev"}[path.stem]
    meta = PACKS[name]
    with np.load(path, allow_pickle=False) as f:
        idx, ids = f["idx"], f["ids"]
    assert idx.shape == (meta["records"], 5 if name == "fit" else 6)
    assert idx.dtype == ids.dtype == np.dtype("<i4") and len(ids) == meta["tokens"]
    assert sha256(idx.tobytes()).hexdigest() == meta["index_sha256"]
    assert sha256(ids.tobytes()).hexdigest() == meta["token_sha256"]
    assert idx[0, -2] == 0 and np.all(idx[1:, -2] == idx[:-1, -2] + idx[:-1, -1])
    assert idx[:, -1].sum() == len(ids) and idx[:, -1].max() == meta["max_length"]
    assert np.all(ids[idx[:, -2]] == 151644) and 151643 not in ids
    if name != "fit":
        assert len(np.unique(idx[:, :3], axis=0)) == 42014
        assert np.bincount(idx[:, 3]).cumsum().tolist() == [990, 26150, 42014]
    else:
        assert np.array_equal(idx[::2, :2], idx[1::2, :2])
        assert np.all(idx[::2, 2] == 0) and np.all(idx[1::2, 2] == 1)
        assert np.array_equal(idx[::2, 0], np.arange(len(idx) // 2))
        assert np.bincount(idx[:, 1]).tolist() == [8454, 1218]
    return idx, ids


def load_base(folder, revision):
    import torch
    from fetch_weights import verify
    from tokenizers import Tokenizer
    from transformers import AutoModelForCausalLM

    meta = next(meta for meta in MODELS.values() if meta["revision"] == revision)
    for file in ["config.json", "model.safetensors.index.json", "tokenizer.json"]:
        assert verify(folder / file, meta["files"][file])
    t = Tokenizer.from_file(str(folder / "tokenizer.json"))
    assert [t.encode(x, add_special_tokens=False).ids for x in ("A", "B")] == [
        [32],
        [33],
    ]
    assert [t.token_to_id(k) for k in ("<|endoftext|>", "<|im_start|>", "<|im_end|>")] == [
        151643,
        151644,
        151645,
    ]
    model, info = AutoModelForCausalLM.from_pretrained(
        folder,
        device_map={"": 0},
        torch_dtype=torch.bfloat16,
        attn_implementation="sdpa",
        local_files_only=True,
        use_safetensors=True,
        trust_remote_code=False,
        output_loading_info=True,
    )
    assert not any(
        info.get(k) for k in ("missing_keys", "unexpected_keys", "mismatched_keys", "error_msgs")
    ), info
    assert model.config.model_type == "qwen2"
    assert all(p.device.type == "cuda" and p.dtype == torch.bfloat16 for p in model.parameters())
    model.config.use_cache = False
    return model


def ab_logits(model, seqs):
    """Right-pad only the future of each final token. Read its two scores."""
    import torch

    device = model.get_input_embeddings().weight.device
    n = len(seqs)
    lengths = [len(x) for x in seqs]
    mat = np.full((n, max(lengths)), 151643, dtype=np.int64)
    for i, seq in enumerate(seqs):
        mat[i, : len(seq)] = seq
    x = torch.from_numpy(mat).to(device)
    backbone = model.get_base_model() if hasattr(model, "get_base_model") else model
    z = backbone.model(input_ids=x, use_cache=False, return_dict=True).last_hidden_state
    last = z[torch.arange(n, device=device), torch.as_tensor(lengths, device=device) - 1]
    logits = backbone.get_output_embeddings()(last)[:, 32:34].float()
    assert logits.shape == (n, 2)
    return logits


def check_logits(model, seqs):
    """Compare a padded batch with separate forwards through the complete causal LM."""
    import torch

    device = model.get_input_embeddings().weight.device
    model.eval()
    with torch.inference_mode():
        batch = ab_logits(model, seqs)
        single = torch.cat(
            [
                model(
                    input_ids=torch.as_tensor(seq, dtype=torch.long, device=device)[None, :],
                    use_cache=False,
                    logits_to_keep=1,
                )
                .logits[:, 0, 32:34]
                .float()
                for seq in seqs
            ]
        )
    delta = float((batch - single).abs().max())
    if not torch.isfinite(batch).all() or not torch.isfinite(single).all() or delta > 0.5:
        raise ValueError(f"Last-token check failed: {delta}")
    print(
        json.dumps(
            {
                "event": "last_token_check",
                "max_error": delta,
                "sign_changes": int((batch.argmax(1) != single.argmax(1)).sum()),
            }
        ),
        flush=True,
    )


def load_qwen(args):
    import torch

    torch.manual_seed(20261219)
    model = load_base(args.model, args.revision)
    if args.adapter is not None:
        from peft import PeftModel

        model = PeftModel.from_pretrained(
            model, args.adapter, is_trainable=False, local_files_only=True
        )
        assert not any(p.requires_grad for p in model.parameters())
    model.eval()
    check_logits(
        model,
        [
            [151644, 8948, 198, 12126, 151645, 198, 151644, 77091, 198],
            [151644, 872, 198, 123, 1024, 90, 250, 30, 151645, 198, 151644, 77091, 198],
        ],
    )

    def predict(seqs):
        with torch.inference_mode():
            y = ab_logits(model, seqs)
        return (y[:, 0] - y[:, 1]).tolist()

    return predict
