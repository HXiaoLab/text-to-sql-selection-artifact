"""Rebuild all endpoint comparisons from the portable, numeric SQL and verifier receipts."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from analyze import analyze

def read(path):
    return json.loads(path.read_bytes())

def unpack(evidence, name, expected_hash):
    raw=gzip.decompress((evidence/(name+'.gz')).read_bytes())
    assert hashlib.sha256(raw).hexdigest()==expected_hash
    return json.loads(raw)

def replay(evidence, output):
    blind=read(evidence/'capture-stage.json')
    rows=unpack(evidence,'capture.json',blind['capture_sha256'])
    orders=unpack(evidence,'catalog.json',blind['catalog_sha256'])
    scores=read(evidence/'scores.json')
    scores_by_q={r['q']:r['verifications'] for r in scores}
    assert len(scores)==len(scores_by_q)==blind['union_arrivals']
    assert sum(map(len,scores_by_q.values()))==blind['eligible_purchases']
    for r in rows:r['verifications']=scores_by_q.get(r['q'],[])
    result=analyze(rows,output)
    paired=read(output/'paired.json')
    for r,o in zip(paired,orders,strict=True):
        assert r['q']==o['q'] and r['source_order']==o['source']
        for ep,choice in o['endpoints'].items():
            observed=r['endpoints'][ep]
            assert choice['order']==observed['new_order'] and choice['singleton']==observed['singleton_key']
    native=read(evidence/'fidelity.json')
    assert len(native['decisions'])==len(scores)
    for expected in native['decisions']:
        arrival=paired[expected['q']]
        assert expected['native_lower_zero']==expected['native_lower_one']==expected['original_winner']==arrival['reference_slot']
    assert len(native['checks'])==min(2,len(scores)) and all(c['matched'] and c['native']==c['recorded'] for c in native['checks'])
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('evidence',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args()
    r=replay(a.evidence,a.output)
    print('Verified',r['arrivals'],'arrivals,',r['union_trigger_arrivals'],'scored pools and',r['acquired_scores'],'distinct scored inputs.')
