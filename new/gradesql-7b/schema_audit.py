"""Compare ordinal-derived verifier context against the original GradeSQL merged release."""
from hashlib import sha256
import json
from pathlib import Path
import struct
from urllib.request import Request,urlopen
import zlib
from zipfile import ZipFile
import re
import sys

REVISION='4b458d80d0bf496ebe7692e8136abc3a95ce884d'
URL=f'https://huggingface.co/datasets/sisinflab-ai/GradeSQL-reproducibility-data/resolve/{REVISION}/data.zip'
START=107435544
SIZE=456388
def obtain():
    req=Request(URL+'?member=spider_test_merged_confirm',headers={'Range':f'bytes={START}-{START+SIZE+511}','Accept-Encoding':'identity'})
    with urlopen(req,timeout=60) as response:
        assert response.headers['Content-Range']==f'bytes {START}-{START+SIZE+511}/9943766753'
        raw=response.read()
    f=struct.unpack_from('<4s5H3I2H',raw);offset=30+f[-2]+f[-1]
    assert raw[30:30+f[-2]]==b'data/spider/test_merged.json' and f[3]==8
    Path('merged.deflate').write_bytes(raw[offset:offset+SIZE])
def main():
    official=zlib.decompress(Path('merged.deflate').read_bytes(),-15)
    assert len(official)==18386190 and zlib.crc32(official)==0x5dbb41a5
    native=json.loads(official)
    with ZipFile('sources.zip') as z:
        source=json.loads(z.read('sampling.json'));meta=json.loads(z.read('metadata.json'))
    selected={r['q']:r['role'] for r in json.loads(Path('capture.json').read_bytes())}
    data=[]
    for i,(n,o,m) in enumerate(zip(native,source,meta,strict=True)):
        schema=re.search(r'Database Schema:\n(.*?)\nThis schema',o['input_seq'],re.S).group(1).strip()
        data.append(dict(q=i,db_match=m['db']==n['db_id'],question_match=m['q']==n['question'],schema_match=schema==n.get('schema'),role=selected.get(i)))
    out=dict(rows=len(data),member_sha256=sha256(official).hexdigest())
    for label in ('frame','natural','stress'):
        rr=list(data if label=='frame' else [r for r in data if r['role']==label])
        out[label]={'n':len(rr),**{k:sum(r[k] for r in rr) for k in ('db_match','question_match','schema_match')},'different_schema_ids':[r['q'] for r in rr if not r['schema_match']]}
    Path('schema-audit.json').write_text(json.dumps(out,sort_keys=True)+'\n')
if __name__=='__main__':
    if '--fetch' in sys.argv:obtain()
    main()
