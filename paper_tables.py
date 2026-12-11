"""Export the numerical paper tables from a completed full offline run."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median

SIZES = ('7', '14', '32')
MODES = ('single', 'dual')


def main(root):
    def read(path):
        return json.loads((root/path).read_text())
    def rows(path):
        with (root/path).open(newline='') as f:
            return list(csv.DictReader(f))
    dest = root/'paper'
    dest.mkdir(exist_ok=True)
    def write(name, columns, records):
        with (dest/(name+'.csv')).open('w', newline='') as f:
            w = csv.writer(f, lineterminator='\n')
            w.writerow(columns.split())
            w.writerows(records)

    q = read('a100/quality.json')
    j = read('a100/judges.json')
    judges = j['frozen']['judges']
    votes = {(r['panel'], r['order']):r for r in rows('systems/schedules/vote-summary.csv')}
    panels = ['Spider/OmniSQL-7B/8','Spider/OmniSQL-14B/8','Spider/OmniSQL-32B/8',
              'BIRD/OmniSQL-7B/8/spider','Spider/OmniSQL-7B/5','Spider/DPC-Qwen7B/5']
    work = []
    def charge(name, count, unit, cell):
        g, r = int(cell['G']), int(cell['R'])
        work.append([name, count, unit, g, r, r-g, 100*(r-g)/g, 100*(r-g)/r])
    for panel in (panels[0], panels[3]):
        v = votes[panel,'frequency']
        charge(panel, v['n'], 'executions', v)
    groups = [b for k,b in read('summary.json')['flash']['bills'].items()
              if k.endswith('/literal/all/source')]
    charge('Flash-SQLite',sum(g['questions'] for g in groups),'scores',
           {a:sum(g[a.lower()+'_v'] for g in groups) for a in ('G','R')})
    charge('LEVER Spider',1032,'scores',q['LEVER']['Spider']['costs']['all'])
    for cohort,guard in [('balanced','G'),('competitive','G'),('BIRD','G'),('BIRD','guard')]:
        v = q['GradeSQL']['costs'][cohort][guard]['all']
        charge('GradeSQL '+cohort+(' guarded' if guard=='guard' else ''), v['n'], 'scores',v)
    canonical = read('a100/pairwise.json')
    charge('Knockout 32B source',132,'directions',canonical['32B']['canonical']['bills']['knockout-source'])
    for mode in MODES:
        charge('Copeland 32B '+mode,132,'directions',judges['32'][mode]['source'])
    assert [row[5] for row in work]==[85,85,0,610,57,3,1872,1061,116,250,486]
    write('table-02-work','selector questions unit G R R_minus_G extra_pct_of_G saved_pct_of_R',work)
    contrasts = []
    for panel in panels:
        a, b = (votes[panel,s] for s in ('frequency','first_frequency'))
        v = [int(r[k]) for r in (a,b) for k in ['G','R','gap']]
        change = [v[i+3]-v[i] for i in (0,1)]
        assert change == [int(b[k+'_change']) for k in ('G','R')]
        contrasts.append([panel,a['n'],*v,*change,*[b[k+'_change'+z] for k in ('G','R')
                         for z in ('_per100','_ci_lo','_ci_hi')]])
    assert [r[8:10] for r in contrasts] == [[-10,-93],[12,-80],[18,-80],[10,-74],[67,-15],[72,-18]]
    write('table-03-voting','panel n frequency_G frequency_R frequency_gap first_G first_R first_gap '
          'change_G change_R G_per100_change G_low G_high R_per100_change R_low R_high',contrasts)
    tour = []
    for mode in MODES:
        for size in SIZES:
            c = judges[size][mode]
            tour.append([mode,size,*[c[o][k] for o in ('source','cross') for k in ('G','R','delta')]])
            if mode == 'single':
                for order in ('source','cross'):
                    aux = canonical[size+'B']['canonical']['bills']['sqlite-copeland-'+order]
                    assert all(aux[k]==c[order][k] for k in ('G','R'))
    write('table-04-copeland','directions size_B source_G source_R source_gap cross_G cross_R cross_gap',tour)
    clocks, repeats = [], []
    for mode in MODES:
        for size in SIZES:
            t = next(r for r in j['live']['timing'] if (r['model'],r['mode'],r['A'],r['B'])==
                     (size,mode,'source-R','source-G'))
            diffs = t['round_ms']
            assert len(diffs)==8 and min(diffs)>0
            clocks.append([mode,size,t['mean_B'],t['mean_A'],t['mean_A_minus_B_ms'],t['sd_ms'],
                           *t['round95'],*t['db95']])
            repeats.append([mode,size,median(diffs),t['round_median_pct'],t['mean_ratio_pct'],
                            max(diffs)/sum(diffs),sum(sorted(diffs)[-2:])/sum(diffs),*diffs])
    write('table-05-latency','directions size_B G_ms R_ms gap_ms SD_ms round_lo round_hi db_lo db_hi',clocks)
    write('round-sensitivity','directions size_B median_gap_ms median_saved_pct pooled_saved_pct '
          'largest_share top_two_share '+' '.join(f'gap_ms_{k}' for k in range(1,9)),repeats)
    engines=read('a100/plot-data.json')['engines']
    write('table-06-fetch','workload preview_ms cap_ms full_ms rho_ms cV_ms full_minus_cap_ms db_lo db_hi',
          [[k,*engines[k]['policies_mean_ms'],engines[k]['acquisition_per_saved_score_ms'],
            engines[k]['cV_ms'],*engines[k]['U_minus_S_ms_95']] for k in
            ('spider_sqlite','spider_pg','spider_duck','bird_pg','bird_duck')])
    ex = []
    def add(label, panel, c):
        ex.append([label,panel,c['correct'],c['n'],100*c['correct']/c['n']])
    for label,results,panels in [('Vote',q['vote'],['Spider','BIRD']),
        ('GradeSQL',q['GradeSQL']['EX'],['BIRD','balanced','competitive']),
        ('LEVER',{k:v['EX'] for k,v in q['LEVER'].items()},['Spider','BIRD']),
        ('Flash',q['Flash'],['DPC','Luthor','Spider2Lite'])]:
        for k in panels:
            add(label,'BIRD transfer' if label=='LEVER' and k=='BIRD' else k,results[k])
    def shared(label,correct):
        add(label,'BIRD 132',dict(correct=correct,n=132))
    for k in ['first','first_executable','vote','lever']:
        shared(k,j['frozen']['baselines'][k])
    for m in SIZES:
        for mode in MODES:
            shared('Copeland '+m+'B '+mode,judges[m][mode]['gold']['correct'])
    shared('upper_bound',j['frozen']['baselines']['upper_bound'])
    write('table-07-accuracy','reference panel correct scorable EX_pct',ex)
    components = {(x['clients'],x['arm']):x for x in rows('systems/wan/component/selector.csv') if x['stat']=='mean'}
    wan = read('systems/wan/pooled.json')['cells']
    out = []
    for a in ('R','S','U','SB','UB'):
        for clients in ('1','8'):
            c = components[clients,a]
            z = wan[clients+'-'+a]['pooled']
            assert z['requests']==500 and z['rpcs']%5==z['executions']%5==0
            out.append([a,clients,z['executions']//5,z['rpcs']//5,c['acquisition_ms'],
                        c['verifier_including_wait_ms'],z['mean_ms'],z['p95_ms'],z['throughput_rps']])
    write('table-08-wan','policy clients SQL_per_pass RPCs_per_pass acquire_ms verify_ms mean_ms p95_ms req_s',out)
    write('table-09-drift','directions size_B n_per_contract frozen_G frozen_R same_round_G same_round_R',
          [[d[k] for k in ['mode','model','n_per_contract','frozen_G','frozen_R','full_G','full_R']]
           for d in sorted(j['live']['drift'],key=lambda r:(MODES.index(r['mode']),int(r['model'])))])
    print('Exported numeric Tables 2–9 and round sensitivity to',dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', type=Path, help='full replay directory')
    main(parser.parse_args().results.resolve())
