"""Describe paired S/U timings by actual score path from the original empty-cache traces."""
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean, median
from zipfile import ZipFile

def summarize(archive):
    runs = defaultdict(dict)
    with ZipFile(archive) as ledger:
        for run in range(2):
            with ledger.open(f"r{run}a0-services.jsonl") as stream:
                for line in stream:
                    row = json.loads(line)
                    if row['state'] == 'empty' and row['arm'] in ('S', 'U'):
                        runs[run, row['id']][row['arm']] = row['initial']
    groups = defaultdict(list)
    for qid in sorted({qid for _, qid in runs}):
        savings, counts = [], []
        for run in range(2):
            capped, full = (runs[run, qid][arm] for arm in ['S','U'])
            savings.append(capped['ms'] - full['ms'])
            counts.append(len(capped['forwards']) - len(full['forwards']))
        assert counts[0] == counts[1]
        group = 'fewer' if counts[0] > 0 else 'same' if counts[0] == 0 else 'more'
        groups[group].append((counts[0], mean(savings)))
    assert sum(map(len,groups.values())) == 100
    return {g: dict(questions=len(v), fewer_scores=sum(c for c,t in v), 
                    total_ms_saved=sum(t for c,t in v), median_ms_saved=median(t for c,t in v),
                    full_faster=sum(t>0 for c,t in v)) for g,v in sorted(groups.items())}
if __name__ == '__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('archive',type=Path)
    print(json.dumps(summarize(p.parse_args().archive),indent=2))
