"""Build a portable reviewer ZIP from the scoped source tree and the shared measurement files."""
from argparse import ArgumentParser
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('--require-new', action='store_true', help='require all follow-up and enrollment-audit packages')
    p.add_argument('--historical-only', action='store_true', help='assemble the four completed historical replay panels alone')
    args = p.parse_args()
    if args.require_new and args.historical_only:
        p.error('--require-new and --historical-only are incompatible')
    measures = HERE/'measurements'
    if not measures.exists():
        measures = HERE.parent/'preprint'/'anc'
    manifest = measures/'SHA256SUMS'
    files = {k:HERE/k for k in ['README.md','LICENSE.md','SOURCE_GUIDE.md','TAPE_SHA256SUMS','assemble.py','run.py','replay.py']}
    for directory in ['tapes','policies','source']:
        for path in (HERE/directory).rglob('*'):
            if path.is_file() and not any(k.startswith('.') or k=='__pycache__' for k in path.relative_to(HERE).parts):
                if path.suffix not in {'.py','.json','.gz'}:
                    raise ValueError(f'Unexpected format {path}')
                files[path.relative_to(HERE).as_posix()] = path
    for line in manifest.read_text().splitlines():
        expected, name = line.split('  ', 1)
        path = measures/name
        if Path(name).name != name or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f'Invalid measurement entry {name}')
        files['measurements/'+name] = path
    files['measurements/SHA256SUMS'] = manifest
    for name in ([] if args.historical_only else ['lever-cuda', 'gradesql', 'gradesql-7b', 'lever-5080', 'spider2-extension', 'tableqa-extension', 'third-vote', 'bird-purchase-order', 'bird-position', 'lever-cache-purchase', 'bird-vote-transfer', 'dpc-cross-generator', 'section5', 'snapshot-audit']):
        folder = HERE/'new'/name
        if not folder.is_dir() and not args.require_new:
            continue
        # New studies control exactly which public files enter the archive.
        # SHA256SUMS must include every importable dependency and review.py.
        checksum = folder/'SHA256SUMS'
        entries = {}
        for line in checksum.read_text().splitlines():
            expected, member = line.split('  ',1)
            rel = Path(member)
            if rel.is_absolute() or any(part.startswith('.') for part in rel.parts):
                raise ValueError(f'Invalid path {member}')
            path = folder/rel
            if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f'External input {path}')
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(f'Checksum failure in {name}/{member}')
            entries[member]=path
        if 'review.py' not in entries:
            raise ValueError(f'Missing review.py in {name}')
        entries['SHA256SUMS']=checksum
        files.update({f'new/{name}/{member}':path for member,path in entries.items()})
    if not args.historical_only:
        proof = HERE / 'math'
        if not proof.is_dir():
            proof = HERE.parent / 'math'
        for name in ['SOURCE_ORDER.md', 'check_source_order.py']:
            files['math/' + name] = proof / name
        figure_source = HERE / 'figures' / 'clock_figure.py'
        if not figure_source.exists():
            figure_source = HERE.parent / 'pvldb' / 'clock_figure.py'
        files['figures/clock_figure.py'] = figure_source
        files['figures/bird_figure.py'] = HERE / 'figures' / 'bird_figure.py'
    payload = {name:path.read_bytes() for name,path in files.items()}
    payload['SHA256SUMS'] = ''.join(f'{hashlib.sha256(blob).hexdigest()}  {name}\n' for name,blob in sorted(payload.items())).encode()
    args.archive.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(args.archive, 'x', compression=ZIP_DEFLATED, compresslevel=9) as out:
        for name, blob in sorted(payload.items()):
            info=ZipInfo(name,date_time=(2026,12,1,0,0,0))
            info.create_system=3
            info.external_attr=0o100644 << 16
            out.writestr(info,blob,compress_type=ZIP_DEFLATED,compresslevel=9)
    print(f'{len(payload)} files; {args.archive.stat().st_size} bytes; SHA-256 {hashlib.sha256(args.archive.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
