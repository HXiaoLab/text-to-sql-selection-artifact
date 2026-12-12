"""Original Flash top-20, p=0.95 sampler with two batches of 16 per question."""
import re

import mlx.core as mx
from mlx_lm.generate import batch_generate
from mlx_lm.sample_utils import apply_top_p


@mx.compile
def top20(logprobs):
    idx = mx.argpartition(-logprobs, kth=19, axis=-1)[..., :20]
    logits = mx.take_along_axis(logprobs, idx, axis=-1).astype(mx.float32)
    return idx, apply_top_p(logits - mx.logsumexp(logits, axis=-1, keepdims=True), .95)


def sample(logprobs):
    idx, logits = top20(logprobs)
    j = mx.random.categorical(logits)[..., None]
    return mx.take_along_axis(idx, j, axis=-1).squeeze(-1)


def draw(model, prompt, seed):
    ids = model.tokens(prompt)
    mx.random.seed(seed)
    prefix = model.prefill(ids[:-1])
    sqls = []
    for _ in range(2):
        result = batch_generate(model.model, model.tokenizer, [[ids[-1]]] * 16,
                                prompt_caches=[prefix] * 16, max_tokens=2048, sampler=sample,
                                prefill_batch_size=16, completion_batch_size=16, return_token_ids=True)
        mx.synchronize()
        assert len(result.texts) == 16
        for s in result.texts:
            blocks = re.findall(r'```sql\s*(.*?)```', s, re.S)
            sqls.append(blocks[-1].strip() if blocks else '')
    return sqls
