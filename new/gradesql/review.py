"""Verify relative file hashes and rebuild all paired decisions from numerical evidence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
from analyze import solve,summarize
from recheck import check
from sensitivity import analyze_stability,audit_decode


def pilot_diagnostics(ledger, generation):
    successful_counts = []
    competing_pools = []
    draws_at_cap = 0
    blanks_at_cap = 0
    blanks_below_cap = 0
    for question, draws in zip(ledger, generation, strict=True):
        assert question['q'] == draws['q']
        if question.get('missing'):
            continue
        successful = [slot for slot in question['slots'] if slot['tier'] > 0]
        text_count = len({slot['text'] for slot in successful})
        successful_counts.append(text_count)
        if text_count > 1:
            scores = {entry['key']:entry['score'] for entry in question['verifications']}
            competing_pools.append({
                'question':question['q'], 'distinct_successful_texts':text_count,
                'distinct_successful_outputs':len({slot['result'] for slot in successful}),
                'distinct_successful_scores':len({scores[slot['key']] for slot in successful}),
            })
        for slot, tokens in zip(question['slots'], draws['output_tokens'], strict=True):
            blank = not question['executions'][slot['text']]['issued']
            if tokens == 128:
                draws_at_cap += 1
                blanks_at_cap += blank
            else:
                blanks_below_cap += blank
    histogram = {n:successful_counts.count(n) for n in sorted(set(successful_counts))}
    assert histogram == {0:45, 1:11, 2:1, 3:1}
    assert [pool['distinct_successful_scores'] for pool in competing_pools] == [1, 1]
    assert (draws_at_cap, blanks_at_cap, blanks_below_cap) == (136, 130, 0)
    return {'requests_by_distinct_successful_texts':histogram, 'competing_pools':competing_pools,
            'draws_at_cap':draws_at_cap, 'blanks_at_cap':blanks_at_cap, 'blanks_below_cap':blanks_below_cap}


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);out=p.parse_args().output.resolve()
    if out==HERE or HERE in out.parents:raise ValueError('choose a separate review output directory')
    manifest={}
    for line in (HERE/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        digest,name=line.split('  ',1);file=HERE/name
        if name in manifest or Path(name).is_absolute() or '..' in Path(name).parts or sha256(file.read_bytes()).hexdigest()!=digest:raise ValueError('invalid or mismatching entry '+name)
        manifest[name]=digest
    actual={file.relative_to(HERE).as_posix() for file in HERE.rglob('*') if file.is_file() and file.name!='SHA256SUMS' and '__pycache__' not in file.parts}
    assert actual==set(manifest)
    src=HERE/'recorded'; ledger=json.loads((src/'ledger.json').read_bytes());assert [q['q'] for q in ledger]==list(range(64))
    rows=[solve(r) for r in ledger];summary=summarize(rows,ledger);assert all(len(r['slots'])==(0 if r.get('missing') else 4) for r in ledger)
    inputs=json.loads((src/'source.json').read_bytes());split=json.loads((HERE/'source/split.json').read_bytes());assert all(r['sha256']==f['sha256'] and r['bytes']==f['bytes'] for r,f in zip(inputs,split['families'],strict=True));assert len(set(r['sha256'] for r in inputs))==8
    seal=json.loads((src/'panel-seal.json').read_bytes())
    for name in ('source.json','generation.json'):
        obj=(src/name).read_bytes();assert sha256(obj).hexdigest()==seal[name]['sha256'] and len(obj)==seal[name]['bytes']
    gen=json.loads((src/'generation.json').read_bytes());assert len(gen)==len(ledger) and all(len(g['output_tokens'])==len(r['slots']) for g,r in zip(gen,ledger,strict=True))
    load=lambda n:json.loads((src/n).read_bytes())
    sensitivity=analyze_stability(ledger,load('stability.json'))
    audit_decode(ledger,load('supplement.json'),load('synthetic-check.json'),load('weight-audit.json'))
    observed_pairs=load('pair-scan.json')
    expected_pairs=[(q['q'],j,i) for q in ledger for i,a in enumerate(q['executions']) for j,b in enumerate(q['executions'][:i]) if a['tier']>0 and a['result']==b['result']]
    assert expected_pairs==[(p['q'],*p['texts']) for p in observed_pairs] and all(p['ordinary'] for p in observed_pairs)
    out.mkdir(parents=True,exist_ok=True)
    for name,obj in [('paired.json',rows),('summary.json',summary),('sensitivity.json',sensitivity)]:
        buf=(json.dumps(obj,indent=2,sort_keys=True)+'\n').encode();assert (src/name).read_bytes()==buf;(out/name).write_bytes(buf)
    check(src)
    report={'status':'passed','verified_relative_files':len(manifest),'arrivals':len(ledger),'actual_requests':sum(bool(r['slots']) for r in ledger),'actual_generated_slots':sum(len(r['slots']) for r in ledger),'sql_cache_build':summary['x'],'result_scores':summary['result_paid'],'text_scores':summary['text_paid'],'delta_per_100_with_interval':summary['paid_delta_v_per_100']}
    report['opportunity_and_truncation'] = pilot_diagnostics(ledger,gen)
    (out/'review.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');print(json.dumps(report,sort_keys=True))

if __name__=='__main__':main()
