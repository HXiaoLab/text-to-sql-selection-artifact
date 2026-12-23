"""Run the prespecified, label-blind, two-way Gemma 2 picker on one CUDA device."""

import csv
import json
import math
from hashlib import file_digest, sha256
from pathlib import Path
from time import time

import numpy as np

HEADER = ["qid", "i", "j", "pick", "delta", "tokens"]
BUDGET = [990, 26150, 42014]


def sha(p):
    with p.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def event(tag, **values):
    obj = {"event": tag, "utc": round(time(), 2), **values}
    print(json.dumps(obj, separators=(",", ":")), flush=True)


def inspect(p):
    with np.load(p, allow_pickle=False) as packed:
        idx = packed["idx"]
        ids = packed["ids"]
    ref = json.loads(Path(__file__).with_name("inputs.json").read_text())
    assert sha256(ids.tobytes()).hexdigest() == ref["token_sha256"]
    assert sha256(idx.tobytes()).hexdigest() == ref["idx_sha256"]
    assert len(ids) == ref["tokens"] and idx.shape == (42014, 6)
    assert ids.min() == 2 and len(np.unique(idx[:, :3], axis=0)) == 42014
    assert np.all(ids[idx[:, 4]] == 2) and np.count_nonzero(ids == 2) == 42014
    assert np.all((idx[:, 5] > 0) & (idx[:, 5] <= 8192))
    assert np.bincount(idx[:, 3]).cumsum().tolist() == BUDGET
    return idx, ids


def batches(idx, max_tokens, max_attention):
    # Complete each stage. Keep similar lengths together to minimize padding.
    for stage in (0, 1, 2):
        selection = [tuple(map(int, z)) for z in idx[idx[:, 3] == stage]]
        selection.sort(key=lambda r: (-r[5], r[:3]))
        pos = 0
        while pos < len(selection):
            size = selection[pos][5]
            n = max(1, min(32, max_tokens // size, max_attention // (size * size)))
            yield stage, selection[pos : pos + n]
            pos += n


def select(model, seqs):
    import torch

    n = max(map(len, seqs))
    mat = np.zeros((len(seqs), n), dtype=np.int64)
    for k, row in enumerate(seqs):
        mat[k, : len(row)] = row
    x = torch.from_numpy(mat).to("cuda")
    with torch.inference_mode():
        logits = model(
            input_ids=x, attention_mask=(x != 0).long(), use_cache=False, return_dict=True
        ).logits.float()
    assert logits.shape == (len(seqs), 2)
    gaps = (logits[:, 0] - logits[:, 1]).tolist()
    assert all(map(math.isfinite, gaps))
    return gaps


def smoke(model, folder):
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tok.no_padding()
    tok.no_truncation()
    # New, artificial inputs. Label order is fixed by the config, never inferred
    # by choosing whichever polarity improves agreement on study questions.
    pair = [
        ("SELECT COUNT(*) FROM Pet", "Rows: 1, Columns: 1, Results: [(3,)]"),
        ("SELECT name FROM Pet", "Rows: 3, Columns: 1, Results: [('Rio',), ('Pie',), ('Dot',)]"),
    ]
    prompts = []
    for a, b, hint in ((0, 1, "Count every pet."), (1, 0, "The total number of pets is required.")):
        s = (
            "\nInstruction\nChoose the correct SQL for the question.\nDatabase Schema\nCREATE TABLE Pet (name TEXT);\n\n"
            f"Question: How many pets are there?\nHint: {hint}\n\nCandidate A\n{pair[a][0]}\nExecution result\n{pair[a][1]}"
            f'\n\nCandidate B\n{pair[b][0]}\nExecution result\n{pair[b][1]}\n\nJust output the correct answer "A" or "B".\n'
        )
        prompts.append(tok.encode(s).ids)
    assert all(seq[0] == 2 and min(seq) == 2 for seq in prompts)
    alone = [select(model, [seq])[0] for seq in prompts]
    padded = select(model, prompts)
    event("smoke", single=alone, batch=padded)
    if any((a >= 0) != (b >= 0) and abs(a - b) > 1 for a, b in zip(alone, padded)):
        raise ValueError("padding mismatch on synthetic check")


def checked_previous(p, plan):
    if not p.exists():
        return 0, 0
    expected = iter(row for _, batch in plan for row in batch)
    count = tokens = 0
    with p.open("r", encoding="ascii", newline="") as f:
        data = csv.reader(f)
        assert next(data) == HEADER
        for q, i, j, a, d, nt in data:
            line = next(expected)
            assert tuple(map(int, (q, i, j))) == line[:3] and int(nt) == line[5]
            assert math.isfinite(float(d)) and a == ("A" if float(d) >= 0 else "B")
            count += 1
            tokens += int(nt)
    return count, tokens
