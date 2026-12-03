"""Verify every small base configuration and tokenizer blob against the pinned Hugging Face Git object ID."""
from hashlib import sha1, sha256
import json
from pathlib import Path
import sys

def verify(base, manifest):
    expected=json.loads(manifest.read_bytes())
    checked={}
    for name,source in expected.items():
        data=(base/name).read_bytes()
        obj=(sha256(data) if source['algorithm']=='sha256' else sha1(f'blob {len(data)}\0'.encode()+data)).hexdigest()
        assert len(data)==source['size'] and obj==source['oid'],name
        checked[name]=obj
    return checked
if __name__=='__main__':
    Path('base-checked.json').write_text(json.dumps(verify(Path(sys.argv[1]),Path('base-metadata.json')),sort_keys=True)+'\n')
