"""BF16 next-token probabilities and the shared prefill used to generate Luthor candidates."""
from hashlib import sha256
import math

import mlx.core as mx
from mlx.utils import tree_map
from mlx_lm import load


def digest(text):
    return sha256(text.encode()).hexdigest()


class Flash:
    def __init__(self, path):
        self.model, self.tokenizer = load(str(path))
        self.lm = self.model.language_model
        ids = [self.tokenizer.encode(s, add_special_tokens=False) for s in ('Yes', 'No')]
        assert all(len(x) == 1 for x in ids)
        self.labels = [x[0] for x in ids]
        mx.eval(self.model.parameters())
        mx.synchronize()

    def tokens(self, text):
        chat = self.tokenizer.apply_chat_template(
            [{'role': 'user', 'content': text}], tokenize=False,
            add_generation_prompt=True, enable_thinking=False)
        return self.tokenizer.encode(chat, add_special_tokens=False)

    def prefill(self, ids):
        cache = self.lm.make_cache()
        # Chunking limits peak working memory on larger schemas.
        for offset in range(0, len(ids), 512):
            h = self.lm.model(mx.array([ids[offset:offset + 512]]), cache=cache)
            mx.eval(h, *[c.state for c in cache])
        mx.synchronize()
        return cache

    def suffix(self, cache, seqs):
        # Group replication shares immutable MLX arrays; updates go to fresh cache objects.
        if len(seqs) == 1:
            local = [type(c).from_state(tree_map(lambda x: x, c.state)) for c in cache]
        else:
            local = [type(c).merge([c] * len(seqs)) for c in cache]
        lengths = list(map(len, seqs))
        width = max(lengths)
        x = mx.array([s + [0] * (width - len(s)) for s in seqs])
        h = self.lm.model(x, cache=local)[mx.arange(len(seqs)), mx.array(lengths) - 1, :]
        logits = self.lm.model.embed_tokens.as_linear(h) if self.lm.args.tie_word_embeddings else self.lm.lm_head(h)
        data = logits[:, self.labels].astype(mx.float32)
        mx.eval(data)
        pairs = data.tolist()
        mx.synchronize()
        return [(a, b, 1 / (1 + math.exp(b - a))) for a, b in pairs]

    def warm(self):
        prompt = 'Here is a toy question. Answer Yes or No. '
        ids = self.tokens(prompt)
        cache = self.prefill(ids[:-10])
        for count in (1, 4):
            self.suffix(cache, [ids[-10:]] * count)


def forward(model, ids, labels):
    import mlx.core as mx
    x=mx.array([ids])
    mx.eval(x)
    lm=model.language_model
    h=lm.model(x)[:, -1:, :]
    if lm.args.tie_word_embeddings:
        logits=lm.model.embed_tokens.as_linear(h)
    else:
        logits=lm.lm_head(h)
    pair=logits[0,-1,labels].astype(mx.float32)
    mx.eval(pair)
    a,b=map(float,pair.tolist())
    return 1 / (1 + math.exp(b-a))
