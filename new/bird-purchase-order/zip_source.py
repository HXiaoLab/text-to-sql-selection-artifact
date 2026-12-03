"""Seekable range reader for the two public author ZIPs. Cache under own runtime."""
from pathlib import Path
import io
import re
import urllib.request
import time
import zipfile

URLS = {
    'pred': ('https://drive.usercontent.google.com/download?id=1Mj6uNQxg-eghNK3-u7Zr0Z7iVuQKSgmz&export=download&confirm=t', 83113469),
    'data': ('https://huggingface.co/datasets/seeklhy/OmniSQL-datasets/resolve/e1db8bb10ef11f92eacd8d87801d716ba0e9e9be/data.zip',22214530701)
}


class Remote(io.RawIOBase):
    def __init__(self,name,cache):
        self.url,self.size=URLS[name]
        self.cache=Path(cache)/'ranges'/name
        self.cache.mkdir(parents=True,exist_ok=True)
        self.pos=0

    def tell(self):
        return self.pos

    def seek(self,offset,whence=0):
        self.pos=({0:0,1:self.pos,2:self.size}[whence]+offset)
        return self.pos

    def read(self,n=-1):
        if self.pos<0: raise ValueError('negative offset')
        end=min(self.size,self.pos+n if n>=0 else self.size)
        if self.pos>=end:return b''
        dest=self.cache/f'{self.pos}-{end-1}'
        if not dest.exists():
            span=f'{self.pos}-{end-1}'; sep='&' if '?' in self.url else '?'
            for k in range(4):
                try:
                    req=urllib.request.Request(self.url+sep+'block='+span,headers={'Range':'bytes='+span})
                    with urllib.request.urlopen(req,timeout=60) as r:
                        if r.status!=206 or r.headers.get('Content-Range') != f'bytes {span}/{self.size}':raise ValueError('wrong range')
                        val=r.read()
                    if len(val)!=end-self.pos:raise ValueError('short response')
                    dest.write_bytes(val);break
                except (OSError,ValueError):
                    if k==3:raise
                    time.sleep(1+k)
        data=dest.read_bytes()
        assert len(data)==end-self.pos
        self.pos=end
        return data


def archive(kind,cache):
    return zipfile.ZipFile(Remote(kind,cache))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('cache');a=p.parse_args()
    for kind in URLS:
        z=archive(kind,a.cache)
        print(kind,len(z.infolist()))
        for e in z.infolist():
            if re.search('sciencebenchmark|ehrsql',e.filename,re.I) and (re.search('7B.*sampling_\\.json|dev\\.json|\\.sqlite$',e.filename,re.I)):
                print(e.filename,e.compress_size,e.file_size)
