"""Freeze public-record positions from an opaque source identity ledger."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


def order(kind, identity):
    return sha256(f'third-vote-v1|{kind}|{identity}'.encode()).digest()


def split(source, exposure):
    prior = set(exposure['matches'])
    families = {}
    for entry in source['families']:
        if not entry['questions']:
            continue
        identity = entry['db']
        if identity in families:
            assert sorted((r['table'], r['full']) for r in entry['tables']) == sorted(
                (r['table'], r['full']) for r in families[identity]['tables'])
            assert entry['questions'] == families[identity]['questions']
        families[identity] = entry
    accepted, taken_bodies, taken_texts = [], set(), set()
    for identity in sorted(families, key=lambda k: order('db', k)):
        entry = families[identity]
        tables = entry['tables']
        bodies = {r['body'] for r in tables if r['rows']}
        if (not bodies or bodies & taken_bodies or identity in prior
            or entry['shared_tableqa']['full'] or entry['shared_tableqa']['body']
            or any(t[k] in prior for t in tables for k in ('body', 'full'))):
            continue
        questions = sorted(entry['questions'], key=lambda q: (order('q', q['q']), q['i']))
        chosen = []
        for q in questions:
            if (q['q'] in taken_texts or q['q'] in {c['q'] for c in chosen}
                or q['overlap'] or prior.intersection((q['q'], q['id']))):
                continue
            chosen.append({k: q[k] for k in ('i','q','id')})
            if len(chosen) == 3:
                break
        if len(chosen) < 3:
            continue
        taken_bodies.update(bodies)
        taken_texts.update(x['q'] for x in chosen)
        accepted.append(dict(db=identity, questions=chosen, tables=tables))
        if len(accepted) == 16:
            break
    return dict(database_families=len(families), selected=accepted)


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    for arg in ('ledger','exposure','output'):
        p.add_argument(arg,type=Path)
    a=p.parse_args()
    plan=split(json.loads(a.ledger.read_bytes()),json.loads(a.exposure.read_bytes()))
    a.output.write_text(json.dumps(plan,indent=2)+'\n')
