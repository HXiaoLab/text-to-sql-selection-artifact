"""Pinned official model assets. This helper runs inside the corresponding model environment."""
import hashlib
import json
import os
from pathlib import Path
import sys
from huggingface_hub import snapshot_download

PINS=json.loads(Path(__file__).with_name('models.json').read_text())
def resolve(key):
    meta=PINS[key]; override=os.getenv('A100_MODEL_'+key.upper())
    directory=Path(override).resolve() if override else Path(snapshot_download(meta['repo'],revision=meta['revision'],allow_patterns=list(meta['files']),local_files_only=os.environ.get('HF_HUB_OFFLINE')=='1'))
    if not directory.is_dir():raise FileNotFoundError(directory)
    for name,ref in meta['files'].items():
        p=directory/name
        if not p.is_file() or (ref.get('size') is not None and p.stat().st_size!=ref['size']): raise ValueError(f'{key}/{name}: 缺失或长度不符')
        if ref.get('sha256'):
            # Seeded directories can contain arbitrary bytes. HF cache paths name verified LFS objects.
            if override or p.resolve().name!=ref['sha256']:
                with p.open('rb') as f:h=hashlib.file_digest(f,'sha256').hexdigest()
                if h!=ref['sha256']:raise ValueError(f'{key}/{name}: SHA256 不一致')
        elif ref.get('gitblob'):
            with p.open('rb') as f: blob=f.read()
            if hashlib.sha1(b'blob '+str(len(blob)).encode()+b'\0'+blob).hexdigest()!=ref['gitblob']:raise ValueError(f'{key}/{name}: Git blob 不一致')
    return str(directory)
if __name__=='__main__':
    directory=resolve(sys.argv[1])
    if len(sys.argv)==3:Path(sys.argv[2]).write_text(directory)
    else:print(directory)
