"""Build the ID-only draw using Yale Spider TEST question indices and DB labels."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import sys
from zipfile import ZipFile

def key(value):
    return hashlib.sha256(('grade7b-spider-test-v1|' + str(value)).encode()).hexdigest()

def sample(metadata):
    groups = defaultdict(list)
    for q, row in enumerate(metadata):
        groups[row['db_id']].append(q)
    assert len(groups) == 40 and len(metadata) == 2147
    by_db = {db: sorted(group, key=key) for db, group in sorted(groups.items())}
    natural = [q for group in by_db.values() for q in group[:2]]
    reserves = [group[rank] for rank in range(2, 12) for group in by_db.values() if len(group) > rank]
    return {'natural': natural, 'screen_order': reserves,
            'database_by_id': {q: db for db, group in by_db.items() for q in group[:12]},
            'population_by_db': {db: len(group) for db, group in by_db.items()}}

if __name__ == '__main__':
    with ZipFile(sys.argv[1]) as z:
        rows = json.loads(z.read('spider_data/test.json'))
    Path(sys.argv[2]).write_text(json.dumps(sample(rows), indent=2, sort_keys=True)+'\n')
