import mlx.core as mx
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


