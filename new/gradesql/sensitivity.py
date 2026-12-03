"""Rebuild the registered conservative substitution and count actual materialized substitutions."""
from copy import deepcopy
import json
from pathlib import Path
from analyze import solve, summarize


def analyze_stability(ledger, checks):
    conservative = deepcopy(ledger)
    primary = [solve(r) for r in ledger]
    substitutions = []
    total_reads = 0
    for row, guarded, info, selection in zip(ledger, conservative, checks, primary, strict=True):
        assert row['q'] == info['q']
        texts = info['checks']
        assert len(texts) == len(row['executions'])
        total_reads += sum(t['reads'] for t in texts)
        for t, execution in zip(texts, row['executions'], strict=True):
            assert t['text'] == execution['text']
            assert t['reads'] == 2 * execution['issued']
            assert t['allow'] == (t['stable'] and execution['rows'] <= 1 and not (t['limit'] or t['date'] or t['volatile']))
        for s in guarded['slots']:
            s['result'] = s['result'] if texts[s['text']]['allow'] else 100 + s['text']
        if row['slots']:
            native = row['slots'][selection['reference_slot']]
            served = row['slots'][selection['result_slot']]
            if native['text'] != served['text']:
                assert native['result'] == served['result'] and native['tier'] > 0
                ix = [native['text'], served['text']]
                substitutions.append(dict(q=row['q'], family=row['family'], text_ids=ix,
                    rows=row['executions'][ix[0]]['rows'],
                    **{k:[texts[i][k] for i in ix] for k in ('stable','allow','date','volatile','ordered','limit')}))
    strict = [solve(r) for r in conservative]
    vals = summarize(strict, conservative)
    return {'substitutions':substitutions, 'diagnostic_reexecutions':total_reads, 'conservative_rows':strict,
            'conservative_summary':vals}


def audit_decode(ledger, supplement, synthetic, weights):
    assert synthetic['shortened_position'] == synthetic['full_position'] and synthetic['shortened_score'] == synthetic['full_score']
    assert synthetic['publisher_score'] == synthetic['full_score']
    extra = {s['q']:s for s in supplement}
    for family in range(8):
        row = next(q for q in ledger if q['family']==family and q['slots'])
        key = row['verifications'][0]
        if row['q'] in extra:
            s=extra.pop(row['q'])
            assert (s['key'],s['family'],s['score'],s['decision_position']) == (0,family,key['score'],key['decision_position'])
        else:
            assert (key['repeat_score'],key['repeat_position']) == (key['score'],key['decision_position'])
    assert not extra
    layers=weights['layers']
    assert layers and len({r['name'] for r in layers})==len(layers)
    assert all(len(r['native_bf16_sha256'])==64 for r in layers)
    assert sum(r['bytes'] for r in layers)==weights['total_merged_bytes']


if __name__=='__main__':
    import sys
    p=Path(sys.argv[1]); load=lambda name:json.loads((p/name).read_bytes())
    v=analyze_stability(load('ledger.json'),load('stability.json'))
    audit_decode(load('ledger.json'),load('supplement.json'),load('synthetic-check.json'),load('weight-audit.json'))
    (p/'sensitivity.json').write_text(json.dumps(v,indent=2,sort_keys=True)+'\n',encoding='utf8')
