"""Verify the public roster and recompute the counts without data, inference, or network."""
import argparse
from collections import Counter
import json
from pathlib import Path

from freeze import HERE, save


def status(pair):
    g,r = pair['G'],pair['R']
    if g['status'] != 'ok' or r['status'] != 'ok':
        return 'G_' + g['status'] + '_R_' + r['status']
    if g['ord'] == r['ord']:
        assert g['rows']==r['rows'] and g['bag']==r['bag'] and g['arity']==r['arity']
        return 'ordered_equal'
    return 'order_only' if g['bag']==r['bag'] else 'bag_different'


def quantify(folder):
    m = json.loads((folder/'manifest.json').read_bytes())
    data = json.loads((folder/'records.json').read_bytes())
    w = json.loads((folder/'witness.json').read_bytes())
    records = data['records']
    by_id = {p['id']:p for p in m['pairs']}
    dbs = set(p['db'] for p in m['pairs'])
    coords = {(r['id'],r['engine'],r['image']):r for r in records}
    assert len(records)==len(coords)
    expected = set()
    for key,p in by_id.items():
        db = p['db']
        assert p['G']['sql_sha256'] != p['R']['sql_sha256']
        for engine in ('sqlite','duckdb'):
            expected.add((key,engine,db))
            assert coords[key,engine,db]['panels']==['d0']
        for image in m['images']:
            if db != image['db']:
                continue
            panels = []
            if image['query_index']==p['query_index']:
                panels.append('matched')
            if image['version']==0 and image['query_index'] in range(5):
                panels.append('fixed')
            if panels:
                coord = key,'sqlite',image['name']
                assert coords[coord]['panels']==panels
                expected.add(coord)
    assert set(coords)==expected
    assert set(data['images']) == dbs | {i['name'] for i in m['images']}
    outputs = {}
    for key,p in by_id.items():
        d0 = coords[key,'sqlite',p['db']]['results']
        assert all(v['status']=='ok' and v['ord']==p['ordered_d0'] for v in d0.values())
        outputs[key] = d0['R']
    def panel(rows):
        return dict(pairs=len(set(r['id'] for r in rows)), tests=len(rows),
                    unique_images=len(set(r['image'] for r in rows)),
                    pair_outcomes=dict(Counter(status(r['results']) for r in rows)),
                    native_output_vs_d0=dict(Counter(status(dict(G=r['results']['R'],R=outputs[r['id']])) for r in rows)),
                    fk_checks=dict(Counter(data['images'][r['image']]['foreign_keys'] for r in rows)))
    new_rows = [r for r in records if r['panels']!=['d0']]
    ports = [r for r in records if r['engine']=='duckdb']
    port_changes = {}
    for arm in ('G','R'):
        kinds = Counter()
        for r in ports:
            v = r['results'][arm]
            d0 = outputs[r['id']]
            kind = status(dict(G=v, R=d0))
            if kind=='bag_different' and v['compatible_ord']==d0['compatible_ord']:
                kind='host_type_representation'
            kinds[kind]+=1
        port_changes[arm] = dict(kinds)
    after = w['after']; before = w['before']
    assert w['id']==282 and w['foreign_keys_enabled'] and w['affected_rows']==1
    assert before['tables']['employee']==after['tables']['employee']
    assert after['tables']['evaluation']==before['tables']['evaluation']+1
    assert after['null_employee_ids']==before['null_employee_ids']+1
    assert before['fk_check_rows']==after['fk_check_rows']==0 and before['quick_check']==after['quick_check']==['ok']
    assert before['results']==coords[282,'sqlite',by_id[282]['db']]['results']
    assert before['results']['G']==after['results']['G']
    temporal = json.loads((folder/'temporal.json').read_bytes())
    assert temporal['id']==475
    assert temporal['d0']['results']==coords[475,'sqlite',by_id[475]['db']]['results']
    dated = {}
    for day, entry in temporal['rosters'].items():
        dated[day] = dict(players=entry['rows'], common_ids=entry['common_ids'],
                          equal_six_fields=entry['matching_rows'], equal_country=entry['matching_country_codes'],
                          output_rows=entry['results']['G']['rows'], pair_outcome=status(entry['results']),
                          native_vs_d0=status(dict(G=entry['results']['R'],R=outputs[475])))
    image_stats = [data['images'][i['name']] for i in m['images']]
    return dict(panel_requests=100, substitutions=len(by_id), databases=len(dbs),
                sqlite_d0_exact_pairs=len(outputs),
                matched=panel([r for r in new_rows if 'matched' in r['panels']]),
                fixed=panel([r for r in new_rows if 'fixed' in r['panels']]),
                union=panel(new_rows),
                fk_clean_union=panel([r for r in new_rows if data['images'][r['image']]['foreign_keys']=='ok']),
                generated_image_integrity=dict(Counter(s['foreign_keys'] for s in image_stats)),
                generated_quick_checks_passed=sum(s['quick_check'] for s in image_stats),
                data_change_from_d0=dict(Counter(s['data_change_from_d0'] for s in image_stats)),
                duckdb_pair_outcomes=dict(Counter(status(r['results']) for r in ports)),
                duckdb_per_arm_vs_sqlite=port_changes, dated_wta=dated,
                witness_rows={k:{arm:x['rows'] for arm,x in w[k]['results'].items()} for k in ('before','after')})


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dir', type=Path, default=HERE)
    parser.add_argument('--output',type=Path, help='Write an independently recomputed summary.')
    args = parser.parse_args()
    result = quantify(args.dir)
    if args.output:
        save(args.output,result)
    else:
        assert result==json.loads((args.dir/'summary.json').read_bytes())
        print('Verified %d frozen pairs, %d alternate-image tests, the second engine, the dated WTA rosters, and the one-row witness.' %
              (result['substitutions'],result['union']['tests']))
