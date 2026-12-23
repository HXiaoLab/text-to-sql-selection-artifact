"""Keep a sharded forward on two devices without using a GPU peer read."""

import json
from pathlib import Path


def install(model, torch, verify=True):
    from accelerate.hooks import remove_hook_from_module

    remove_hook_from_module(model, recurse=True)
    body = model.model
    n = len(body.layers)
    assert not body.has_sliding_layers and n == 64
    assert model.lm_head.weight.device.index == body.norm.weight.device.index == 1
    assert body.embed_tokens.weight.device.index == body.rotary_emb.inv_freq.device.index == 0
    for i, m in enumerate(body.layers):
        assert {v.device.index for v in m.parameters()} == {int(i >= n // 2)}
    cache = {}
    check = [verify]

    def move(x):
        if isinstance(x, torch.Tensor):
            if x.device.index == 1:
                return x
            if id(x) not in cache:
                host = x.detach().cpu()
                target = host.to("cuda:1")
                if check[0]:
                    assert torch.equal(host, target.cpu())
                cache[id(x)] = (x, target)
            return cache[id(x)][1]
        if isinstance(x, tuple):
            return tuple(map(move, x))
        if isinstance(x, dict):
            return {k: move(v) for k, v in x.items()}
        if isinstance(x, list):
            return list(map(move, x))
        assert x is None or isinstance(x, (int, bool, float, str))
        return x

    def route(m, args, kwargs):
        return move(args), move(kwargs)

    def finish(m, args, output):
        assert cache and output[0].device.index == 1
        cache.clear()
        check[0] = False

    for m in body.layers[n // 2 :]:
        m.register_forward_pre_hook(route, with_kwargs=True)
    body.layers[-1].register_forward_hook(finish)


def verify_weights(model, path, torch):
    from safetensors import safe_open

    path = Path(path)
    files = json.loads((path / "model.safetensors.index.json").read_text())["weight_map"]
    parameters = dict(model.named_parameters())
    assert set(files) == set(parameters)
    with torch.inference_mode():
        for file in sorted(set(files.values())):
            with safe_open(path / file, framework="pt", device="cpu") as weights:
                for key in weights.keys():
                    assert files[key] == file
                    reference = weights.get_tensor(key)
                    actual = parameters[key]
                    assert torch.equal(actual.cpu(), reference.to(dtype=actual.dtype)), key
    print("all resident tensors matched", len(files), flush=True)
