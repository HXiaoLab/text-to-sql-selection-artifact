"""Reacquire the complete LEVER output cache from original licensed inputs."""
from contextlib import ExitStack
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from zipfile import ZipFile
from execute import collect, unordered_limit, digest, packed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('yale',type=Path)
    parser.add_argument('lever',type=Path)
    args = parser.parse_args()
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/'source-manifest.json').read_text())
    clocks=re.compile(r"""\b(?:current_(?:date|time|timestamp)|random(?:blob)?)\b|['"]now['"]""",re.I)
    for path, wanted in [(args.yale,'00636695dabed6b5f4b8328a16b13e069a2f16591d5efcce57660669c85b121b'),
                         (args.lever,manifest['files']['lever.zip'])]:
        with path.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==wanted
    with ExitStack() as ctx:
        cn={}
        yale=ctx.enter_context(ZipFile(args.yale))
        archive=ctx.enter_context(ZipFile(args.lever))
        member=archive.read('spider/spider_codex_verification_dev.jsonl')
        assert hashlib.sha256(member).hexdigest()==manifest['member']
        frozen=ctx.enter_context(gzip.open(root.parents[1]/'tapes'/'lever.jsonl.gz','rt'))
        write=ctx.enter_context(gzip.open('lever-tape.jsonl.gz','wt'))
        cache={}
        for i,(src,fixed) in enumerate(zip(member.splitlines(),frozen,strict=True)):
            q=json.loads(src)
            tape=json.loads(fixed)
            db=q['metadata']['db_id']
            if db not in cn:
                data=yale.read(f'spider_data/database/{db}/{db}.sqlite')
                assert hashlib.sha256(data).hexdigest()==manifest['db_images'][db]
                path=Path.cwd()/(db+'.sqlite')
                path.write_bytes(data)
                con=sqlite3.connect(path.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
                ctx.callback(con.close)
                con.execute('PRAGMA query_only=ON')
                con.execute('PRAGMA trusted_schema=OFF')
                con.text_factory=lambda b:b.decode('utf-8','replace')
                allowed={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_RECURSIVE}
                con.set_authorizer(lambda action,a,b,d,t: sqlite3.SQLITE_OK if action in allowed and not(action==sqlite3.SQLITE_FUNCTION and str(b).lower() in {'load_extension','readfile','writefile'}) else sqlite3.SQLITE_DENY)
                cn[db]=con
            ss=[]
            for p,s in zip(q['generated_programs'],tape['slots'],strict=True):
                sql=p['code']
                key=(db,sql)
                if key not in cache:
                    cache[key]=collect(sql,cn[db])
                assert p['gen_prob']==s['prior']
                ss.append(dict(sha=digest(sql),prior=s['prior'],logyes=s['logyes'],
                               volatile=bool(clocks.search(sql)),unordered_limit=unordered_limit(sql),**cache[key]))
            print(packed(dict(id=i,db=db,slots=ss,old_single=tape['old_single'])),file=write)
        print('Executed',len(cache),'database/text pairs across',len(cn),'databases.')


if __name__ == '__main__':
    main()
