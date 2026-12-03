"""Check the Spider2 accession census and uncertainty of the original discovery frame."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

def summary():
    frame = json.loads((HERE/'frame.json').read_text())
    obs = json.loads((HERE/'discovery.json').read_text())
    known = {r['id']:r for r in frame}
    eligible = {r['id'] for r in frame if not r['prior_lanes']}
    assert len(known)==len(frame)==135 and all(r['official_database']==r['db'] for r in frame)
    assert eligible=={q['id'] for q in obs} and len(obs)==24
    by_db = defaultdict(list)
    by_family = defaultdict(list)
    for q in obs:
        by_db[q['db']].append(q)
        by_family[q['family']].append(q)
    def tab(rows):
        n=len(rows)
        pos=sum(r['r_x']>r['g_x'] for r in rows)
        assert pos==0 and all(r['r_x']==r['g_x'] for r in rows)
        return dict(n=n, valid=sum(r['native_valid'] for r in rows),g_x=sum(r['g_x'] for r in rows),
                    r_x=sum(r['r_x'] for r in rows),positive=pos,
                    orders_differ=sum(r['orders_differ'] for r in rows),
                    zero_interval_95=[0,1-.025**(1/n)],zero_upper_one_sided_95=1-.05**(1/n))
    families = set(by_db)
    return dict(release_ids=len(frame),exposed=len(frame)-len(eligible),eligible=len(eligible),
                same_database_names=len(frame),official_reworded=sum(not r['normalized_words_equal'] for r in frame),
                original_family_ids=sum(r['db'] in families for r in frame),
                original_family_reworded=sum(r['db'] in families and not r['normalized_words_equal'] for r in frame),
                additional_eligible=0,paid=tab(obs),
                distinct_query_status=dict(Counter(s for q in obs for s in q['statuses'])),
                per_database={k:tab(v) for k,v in sorted(by_db.items())},
                per_family={k:tab(v) for k,v in sorted(by_family.items())})

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',required=True,type=Path)
    dest=p.parse_args().output
    dest.mkdir(parents=True,exist_ok=True)
    if any(dest.iterdir()): p.error('choose an empty directory')
    for line in (HERE/'SHA256SUMS').read_text().splitlines():
        sha,name=line.split('  ',1)
        assert hashlib.sha256((HERE/name).read_bytes()).hexdigest()==sha
    out=summary()
    assert out['paid']['g_x']==163 and out['original_family_ids']==26
    (dest/'report.json').write_text(json.dumps(out,sort_keys=True,indent=2)+'\n')

if __name__=='__main__':
    main()
