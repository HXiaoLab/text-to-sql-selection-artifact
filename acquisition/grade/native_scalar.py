"""GradeSQL native decoder and first Yes/No decision."""

import time

import torch
from transformers import StoppingCriteria, StoppingCriteriaList


class AtDecision(StoppingCriteria):
    def __init__(self, yes, no):
        self.yes, self.no = yes, no

    def __call__(self, input_ids, scores, **kwargs):
        return (input_ids[:, -1] == self.yes) | (input_ids[:, -1] == self.no)


def score(model, inputs, yes, no, seed, *, full=False):
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.cuda.synchronize()
    started = time.monotonic()
    with torch.inference_mode():
        extra = {} if full else dict(stopping_criteria=StoppingCriteriaList([AtDecision(yes, no)]))
        out = model.generate(
            **inputs,
            max_new_tokens=10,
            return_dict_in_generate=True,
            output_scores=True,
            use_cache=False,
            **extra,
        )
    torch.cuda.synchronize()
    secs = time.monotonic() - started
    ids = out.sequences[0, inputs.input_ids.shape[1] :].tolist()
    for idx, token in enumerate(ids):
        if token == yes:
            return torch.softmax(out.scores[idx], dim=-1)[0, yes].item(), idx + 1, len(ids), secs
        if token == no:
            return 0.0, idx + 1, len(ids), secs
    return 0.5, 0, len(ids), secs
