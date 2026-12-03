"""Produce sealed pools and per-question measured generation times from public inputs."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
from time import perf_counter_ns

import mlx.core as mx
from mlx_lm.generate import batch_generate
from mlx_lm.sample_utils import apply_top_p
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"external"/"sampling"))
from model import Flash, digest, milliseconds


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def lines(path):
    return [json.loads(s) for s in Path(path).read_text().splitlines()]


def append(path, row):
    with Path(path).open('a') as f:
        f.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')


@mx.compile
def top20(logprobs):
    idx = mx.argpartition(-logprobs, kth=19, axis=-1)[..., :20]
    logits = mx.take_along_axis(logprobs, idx, axis=-1).astype(mx.float32)
    return idx, apply_top_p(logits - mx.logsumexp(logits, axis=-1, keepdims=True), .95)


def sample(logprobs):
    idx, logits = top20(logprobs)
    j = mx.random.categorical(logits)[..., None]
    return mx.take_along_axis(idx, j, axis=-1).squeeze(-1)


def generate(q, m, build_schema, template, *, n=32, limit=2048, progress=False):
    start = perf_counter_ns()
    schema = build_schema(Path(q['db_path']), Path(q['description_dir']))
    prompt = template.format(db_details=schema, question=q['question'], evidence=q['evidence'])
    assert prompt == q['prompt']
    ids = m.tokens(prompt)
    seed = int(digest('fair-gen-32-v1|' + q['qid'])[:8], 16)
    mx.random.seed(seed)
    prefix = m.prefill(ids[:-1])
    pre_ms = milliseconds(start)
    sqls, counts, hashes, texts, subclock = [], [], [], [], []
    for first in range(0, n, 16):
        k = min(16, n-first)
        clock = perf_counter_ns()
        result = batch_generate(m.model, m.tokenizer, [[ids[-1]]] * k, prompt_caches=[prefix] * k,
                                max_tokens=limit, sampler=sample, prefill_batch_size=k,
                                completion_batch_size=k, return_token_ids=True)
        mx.synchronize()
        for s, ids_out in zip(result.texts, result.token_ids):
            blocks = re.findall(r'```sql\s*(.*?)```', s, re.S)
            sqls.append(blocks[-1].strip() if blocks else '')
            hashes.append(digest(s))
            counts.append(len(ids_out))
        texts.extend(result.texts)
        subclock.append(milliseconds(clock))
        if progress:
            print(q['qid'], len(sqls), 'slots finished', round(subclock[-1]/1000, 2), 'seconds', flush=True)
    mx.synchronize()
    elapsed = milliseconds(start)
    return sqls, texts, dict(qid=q['qid'], db=q['db'], rank=q['rank'], seed=seed,
                             schema_sha=digest(schema), prompt_sha=digest(prompt), counts=counts,
                             input_tokens=len(ids), text_shas=hashes, sql_shas=list(map(digest, sqls)),
                             batch_ms=subclock, preparation_and_prefill_ms=pre_ms, elapsed_ms=elapsed,
                             peak_gb=mx.get_peak_memory()/1e9)


def inputs(args):
    prep = module(args.prepare, 'frozen_data_builder')
    qs = lines(args.input)
    card = Path(args.card).read_text()
    template = card.split('### Prompt format\n\n```text\n',1)[1].split('```\n\n`{db_details}`',1)[0].rstrip('\n')
    return prep, qs, template


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    for arg in ('model','input','prepare','card','output'):
        p.add_argument(arg, type=Path)
    p.add_argument('--rank', type=int, required=True)
    args = p.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    prep, qs, template = inputs(args)
    out = args.output / 'pool.jsonl'
    done = {q['qid'] for q in lines(out)} if out.exists() else set()
    mx.set_cache_limit(768 * 1024**2)
    model = Flash(args.model)
    model.warm()
    for q in qs:
        if q['rank'] > args.rank or q['qid'] in done:
            continue
        sqls, texts, rec = generate(q, model, prep.schema, template, progress=True)
        assert len(sqls) == 32
        raw = {k:v for k,v in q.items() if k != 'prompt'}
        raw['sqls'] = sqls
        append(args.output / 'completions.jsonl', dict(qid=q['qid'], texts=texts))
        append(args.output / 'generation.jsonl', rec)
        append(out, raw)
        print('sealed', q['qid'], 'tokens', sum(rec['counts']), 'in', round(rec['elapsed_ms']/1000, 2), 's', flush=True)
