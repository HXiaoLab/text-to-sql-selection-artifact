"""Acquire both prompt orders, with a separate journal from the timed service."""
from pathlib import Path
import argparse
import asyncio
import gzip
import json
import uuid
from design import SIZES, MODES, REF, bind, expand, hashes, prefix
from measure import ARMS, attempt, completed, measurement
from panel import load_panel
from server import owned_server, validate_machine, reclaim_interrupted_servers, outfile

ORDERS = ("canonical", "reverse")


def chunks(panel, output):
    pairs = sorted((p for q in panel for p in q.pairs), key=lambda p: p["id"])
    for mode in ORDERS:
        for offset in range(0, len(pairs), 64):
            yield mode, output / f"matrix-{mode}-{offset:04d}", pairs[offset:offset+64]


async def collect(client, panel, output):
    pairs = [p for q in panel for p in q.pairs]
    with attempt(output / ("warmup-" + uuid.uuid4().hex)) as block:
        for fn in (min, max):
            p = fn(pairs, key=lambda p: len(p["prompt"].encode()))
            await measurement(client, [p], False, block)
        block.commit(dict(purpose="warmup", paid=2))
    for mode, base, group in chunks(panel, output):
        if completed(base) is not None:
            continue
        with attempt(base) as block:
            data = {}
            for k, p in enumerate(group):
                winners, _ = await measurement(client, [p], mode=="reverse", block, block.salt + str(k))
                data[p["id"]] = winners[0]
            block.commit(data)


def read_matrix(panel, output):
    wins = {mode:{} for mode in ORDERS}
    for mode, base, group in chunks(panel, output):
        data = completed(base)
        if data is None:
            return None
        assert set(data) == {str(p["id"]) for p in group}
        for p in group:
            winner = data[str(p["id"])]
            assert winner in (p["a"], p["b"])
            wins[mode][p["id"]] = winner
    assert all(len(v)==1129 for v in wins.values())
    return {mode:{str(q.qid):[values[p["id"]] for p in q.pairs] for q in panel}
            for mode,values in wins.items()}


def summary(panel, values):
    costs, winners = {}, {}
    for m in SIZES:
        costs[m] = {}
        for mode in MODES:
            qs, mat, full = expand(panel,m,mode,values)
            counts = dict.fromkeys(ARMS,0)
            for q in qs:
                for arm in ARMS:
                    k, i = prefix(q,arm,mat)
                    assert i == full[q.qid] or (arm.endswith('G') and q.labels[i]==q.labels[full[q.qid]])
                    counts[arm] += k
            costs[m][mode] = counts
    full = g = entry = 0
    for q in panel:
        seq = values["32"]["canonical"][str(q.qid)]
        matches = {(p["i"],p["j"]):v for p,v in zip(q.pairs,seq,strict=True)}
        incumbent = 0
        stop = None
        for k in range(len(q.labels)):
            if stop is None and all(v==q.labels[incumbent] for v in q.labels[k+1:]):
                stop, label = k, q.labels[incumbent]
            if k+1 < len(q.labels):
                incumbent = matches[incumbent,k+1]
        assert label == q.labels[incumbent]
        full += len(q.labels)-1
        g += stop
        if stop == 0:
            entry += len(q.labels)-1
        winners[str(q.qid)] = incumbent
    return dict(copeland=costs, knockout=dict(full=full,R=full,G=g,entry=entry,winners=winners))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--fixture", action="store_true", help="exercise the collector using the frozen judgments")
    args = parser.parse_args()
    if not __debug__:
        raise ValueError("Assertions required")
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    bind(out/"identity.json", dict(protocol=hashes(),fixture=args.fixture))
    panel = load_panel()
    values, changes = {}, {}
    if not args.fixture:
        reclaim_interrupted_servers(out)
    for m in SIZES:
        folder = out / m
        if read_matrix(panel,folder) is None:
            if args.fixture:
                from run import Sim
                asyncio.run(collect(Sim(panel,m),panel,folder))
            else:
                from models import resolve
                from transformers import AutoTokenizer
                device = validate_machine()
                assert device['vram'] >= 75_000_000_000
                device.pop("visible",None)
                bind(folder/"device.json",device)
                model = Path(resolve("q"+m))
                tok = AutoTokenizer.from_pretrained(model, local_files_only=True, trust_remote_code=False)
                tokens = [tok.encode(x, add_special_tokens=False) for x in ("A", "B")]
                assert all(len(x)==1 for x in tokens) and tokens[0]!=tokens[1]
                session = out/"sessions"/(m+"-"+uuid.uuid4().hex)
                with owned_server(model,True,session,[x[0] for x in tokens]) as client:
                    asyncio.run(collect(client,panel,folder))
        result = read_matrix(panel,folder)
        changes[m] = {mode:sum(a!=b for q,seq in result[mode].items()
                              for a,b in zip(seq,REF[m][mode][q],strict=True)) for mode in ORDERS}
        if args.fixture:
            assert sum(changes[m].values()) == 0
        values[m] = result
        print(m+"B", "fixture" if args.fixture else "measured", "2,258 judgments", flush=True)
    frozen = summary(panel,REF)
    assert [frozen["knockout"][k] for k in ("full","R","G","entry")] == [473,473,357,80]
    acquired = summary(panel,values)
    changed = sum(i!=frozen["knockout"]["winners"][q] for q,i in acquired["knockout"]["winners"].items())
    target = out/"references.json.gz"
    if target.exists():
        assert json.loads(gzip.decompress(target.read_bytes())) == values
    else:
        temp = target.with_suffix(".tmp")
        temp.write_bytes(gzip.compress(json.dumps(values).encode(),mtime=0))
        temp.replace(target)
    outfile(out/"comparison.json",dict(fixture=args.fixture,archived=frozen,acquired=acquired,
            changed_judgments=changes,changed_knockout_winners=changed))
    print("32B single-order knockout, changed SQL winners", changed, "of 132")


if __name__ == "__main__":
    main()
