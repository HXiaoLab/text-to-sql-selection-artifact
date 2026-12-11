"""Rebuild every measured plot input from the numerical replays."""
import argparse
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def same(x, y, key="root"):
    if isinstance(y, dict):
        if set(x) != set(y):
            raise ValueError(f"{key}: different fields {set(x)^set(y)}")
        for k in x:
            same(x[k], y[k], f"{key}.{k}")
    elif isinstance(y, list):
        for i, (u, v) in enumerate(zip(x, y, strict=True)):
            same(u, v, f"{key}[{i}]")
    elif isinstance(y, (float, int)):
        if not math.isclose(x, y, rel_tol=1e-11, abs_tol=1e-8):
            raise ValueError(f"{key}: {x} != {y}")
    elif x != y:
        raise ValueError(f"{key}: {x} != {y}")


def build(root):
    def read(name):
        return json.loads((root/(name+'.json')).read_text())
    point, engines, judges, quality = map(read, ('pointwise','engines','judges','quality'))
    # Same 132 pools, independently aggregated in the quality and judge paths.
    counts = quality['LEVER']['BIRD132']['counts']
    same(judges['frozen']['baselines'], {k:counts[v] for k,v in
        zip(('first','first_executable','vote','lever','upper_bound'),
            ('first','executable','vote','best','oracle'))})
    data = judges['plot_data']
    data['credit'] = quality['credit'] + data['credit']
    for j in (2,4):
        data['credit'][j]['label'] = '   ' + data['credit'][j]['label'].strip()
    data['batch'] = {}
    for b, sweep in point['batch'].items():
        row = data['batch'][b] = {}
        for k in ['G','R']:
            a = sweep['arms']['P'+k]
            row[k] = dict(mean=a['ms']['mean'], p95=a['ms']['p95'], paid_per100=a['paid_per_100'],
                          over_per100=a['overshoot_per_100'])
        row.update(R_minus_G_ms_95=sweep['PR_minus_PG_ms'], S_minus_U_ms_95=sweep['S_minus_U_ms'],
                   extra_ms_per_read_95=sweep['extra_ms_per_read'])
    sqlite = point['batch']['1']
    z, s, u = (sqlite['arms'][a] for a in ('R','S','U'))
    saved = s['paid_per_100']-u['paid_per_100']
    mean, low, high = sqlite['S_minus_U_ms']
    data['engines'] = {'spider_sqlite': dict(
        cX_ms=sqlite['U_cost_per_read_ms'], cV_ms=z['scoring_ms']*100/z['paid_per_100'],
        acquisition_per_saved_score_ms=(u['acquisition_ms']-s['acquisition_ms'])*100/saved,
        U_minus_S_ms_95=[-mean,-high,-low], extra_reads=2*(u['reads_per_100']-s['reads_per_100']),
        saved_scores=2*saved, policies_mean_ms=[a['ms']['mean'] for a in (z,s,u)])}
    for name in ['bird_duck','bird_pg','spider_duck','spider_pg']:
        cell = engines[name]
        v = cell['contrasts']['U-S']
        data['engines'][name] = dict(
            **{k:cell[k] for k in ('cX_ms','cV_ms','acquisition_per_saved_score_ms','extra_reads','saved_scores')},
            U_minus_S_ms_95=[v['mean_ms'],*v['db95_ms']],
            policies_mean_ms=[cell['policies'][k]['mean_ms'] for k in ('Zero','S','U')])
    return data


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path,help='folder containing the four replay reports')
    root = p.parse_args().directory
    data = build(root)
    same(data,json.loads((HERE/'plot-data.json').read_text()))
    (root/'plot-data.json').write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')
    print('Verified the 132-pool controls and every aggregate for Figures 3–6.')
