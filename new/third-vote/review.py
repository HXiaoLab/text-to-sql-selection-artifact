"""Use the deidentified release to verify the complete cold voting study."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
sys.dont_write_bytecode=True
from compute import run


def main():
    here=Path(__file__).resolve().parent
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    output=parser.parse_args().output.resolve()
    if output==here or here in output.parents:raise ValueError('choose a separate output directory')
    files={}
    for line in (here/'SHA256SUMS').read_text().splitlines():
        digest,name=line.split('  ',1); file=here/name
        assert name not in files and not Path(name).is_absolute() and '..' not in Path(name).parts
        assert sha256(file.read_bytes()).hexdigest()==digest
        files[name]=digest
    assert set(files)=={p.relative_to(here).as_posix() for p in here.rglob('*') if p.is_file() and p.name!='SHA256SUMS' and '__pycache__' not in p.parts}
    recorded=here/'recorded';paths,summary=run(recorded,here/'source')
    output.mkdir(parents=True,exist_ok=True)
    for n,o in [('summary.json',summary),('paths.json',paths)]:
        blob=(json.dumps(o,sort_keys=True,indent=2)+'\n').encode()
        assert (recorded/n).read_bytes()==blob
        (output/n).write_bytes(blob)
    report=dict(status='passed',relative_hashes=len(files),questions=summary['n'],families=summary['families'],draws=summary['counts']['draws'],cold_cells=len(paths),
        reference_comparisons=sum(2*len(v) for v in paths.values()))
    (output/'review.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n',encoding='utf8')
    print(json.dumps(report,sort_keys=True))


if __name__=='__main__':main()
