"""Seal the frame first; project only generator SQL, never evaluator SQL, in materialize."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from prepare import HERE, RUNTIME, digest, save, select
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from zip_source import archive

SOURCE = 'omni-spider2'
EXCLUDED = set('aan_1 address_1 advertising_agencies art_1 bakery_1 bbc_channels bike_racing boat_1 book_1 book_press book_review car_racing car_road_race club_leader conference country_language cre_doc_workflow cre_doc_and_collections cre_students_information_systems customers_and_orders district_spokesman e_commerce government_shift headphone_store institution_sports movie_2 online_exams pilot_1 planet_1 real_estate_rentals region_building restaurant_bills sing_contest soccer_3 tv_shows university_rank vehicle_driver vehicle_rent video_game warehouse_1 f1 eu_soccer'.split())
QUEST = 'data/spider2_sqlite/test.json'
PRED = 'OmniSQL_eval_results/OmniSQL-7B_test_spider2_sqlite/sampling_.json'
BASE = RUNTIME/'omni'


def frame():
    BASE.mkdir(exist_ok=True,parents=True)
    with archive('data', RUNTIME) as z:
        all_db = {Path(e.filename).stem:e for e in z.infolist() if e.filename.startswith('data/spider2_sqlite/databases/') and e.filename.endswith('.sqlite')}
        keep = {n for n,e in all_db.items() if 16*1024**2 < e.file_size <= 192*1024**2 and e.compress_size <= 35*1024**2 and n.casefold() not in EXCLUDED}
        qbytes = z.read(QUEST)
    # Expose solely public questions and identifiers; do not look up the annotations.
    rows = [{k:r[k] for k in ('db_id','question','instance_id')} for r in json.loads(qbytes)]
    allrows = Counter(r['db_id'] for r in rows)
    picked = select(rows,SOURCE,keep)
    manifest = [dict(source=SOURCE,qid=SOURCE+':'+rows[i]['instance_id'],db=db,rank=rank,index=i,frame_key=h,question_sha=digest(rows[i]['question'])) for rank,db,i,h in picked]
    chosen = {r['db'] for r in manifest}
    inventory = {db:dict(bytes=e.file_size,compress=e.compress_size,crc32=format(e.CRC,'08x'),archive_path=e.filename,questions=allrows[db],eligible=db in keep,selected_db=db in chosen) for db,e in sorted(all_db.items())}
    aggregate = dict(question_member=QUEST,question_sha=digest(qbytes),frame=len(rows),exact_within_db=len({(r['db_id'],r['question']) for r in rows}),databases=inventory,selected=len(picked))
    save(HERE/'omni-manifest.jsonl',manifest)
    (HERE/'omni-frame.json').write_text(json.dumps(aggregate,sort_keys=True,indent=2)+'\n')
    save(BASE/'frame.jsonl',rows)
    return manifest


def materialize():
    manifest = [json.loads(x) for x in (HERE/'omni-manifest.jsonl').read_text().splitlines()]
    inventory = json.loads((HERE/'omni-frame.json').read_text())
    rows = [json.loads(x) for x in (BASE/'frame.jsonl').read_text().splitlines()]
    with archive('pred',RUNTIME) as z:
        pbytes = z.read(PRED)
    preds = json.loads(pbytes)
    assert len(preds)==len(rows)
    for q,p in zip(rows,preds):
        assert q['question'] in p['input_seq'] and len(p['pred_sqls'])==8
    def db_image(db):
        e = inventory['databases'][db]
        p = BASE/(db+'.sqlite')
        if not p.exists():
            with archive('data',RUNTIME) as z:
                data = z.read(e['archive_path'])
            p.write_bytes(data)
        image = p.read_bytes()
        import zlib
        assert len(image)==e['bytes'] and '%08x'%zlib.crc32(image)==e['crc32']
        return db,digest(image)
    selected = sorted({r['db'] for r in manifest})
    with ThreadPoolExecutor(max_workers=2) as pool:
        images = dict(pool.map(db_image,selected))
    output, hashes = [], []
    for m in manifest:
        i=m['index']; db=m['db']; row=rows[i]; sqls=preds[i]['pred_sqls']
        assert m['question_sha']==digest(row['question']) and m['qid']==SOURCE+':'+row['instance_id']
        output.append(dict(source=SOURCE,qid=m['qid'],native_id=row['instance_id'],db=db,rank=m['rank'],index=i,db_path=str(BASE/(db+'.sqlite')),question=row['question'],evidence='',sqls=sqls))
        hashes.append(dict(qid=m['qid'],db=db,sha=[digest(s) if isinstance(s,str) else None for s in sqls]))
    save(BASE/'inputs.jsonl',output)
    save(HERE/'omni-pool-hashes.jsonl',hashes)
    (HERE/'omni-sources.json').write_text(json.dumps(dict(prediction_member=PRED,prediction_sha=digest(pbytes),widths=dict(Counter(len(p['pred_sqls']) for p in preds)),db_sha=images),indent=2,sort_keys=True)+'\n')
    print('wrote',len(output),'questions',len(images),'databases')


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('action',choices=['frame','materialize']); args=parser.parse_args()
    if args.action=='frame':
        selected=frame();print('selected',len(selected),'on',sorted(set(r['db'] for r in selected)))
    else:
        materialize()
