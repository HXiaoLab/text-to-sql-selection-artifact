"""Build a portable reviewer ZIP from the scoped source tree and the shared measurement files."""
from argparse import ArgumentParser
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent


def verified_members(folder):
    """Return only the relative files approved in this module's manifest."""
    members = {}
    for line in (folder / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        relative = Path(name)
        path = folder / relative
        if relative.is_absolute() or any(part.startswith('.') for part in relative.parts):
            raise ValueError(f'Invalid member {name}')
        if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
            raise ValueError(f'External input {name}')
        if name in members or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Invalid checksum entry {name}')
        members[name] = path
    members['SHA256SUMS'] = folder / 'SHA256SUMS'
    return members


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('archive', type=Path)
    p.add_argument('--require-new', action='store_true', help='require all follow-up and enrollment-audit packages')
    p.add_argument('--historical-only', action='store_true', help='assemble the four completed historical replay panels alone')
    args = p.parse_args()
    if args.require_new and args.historical_only:
        p.error('--require-new and --historical-only are incompatible')
    measures = HERE/'measurements'
    if not (measures/'SHA256SUMS').is_file():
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
        entries = verified_members(folder)
        if 'review.py' not in entries:
            raise ValueError(f'Missing review.py in {name}')
        files.update({f'new/{name}/{member}':path for member,path in entries.items()})
    if not args.historical_only:
        for module in ['measurements/bird', 'measurements/systems', 'measurements/appendices', 'figures']:
            folder = HERE / module
            if not (folder / 'SHA256SUMS').exists() and not args.require_new:
                continue
            members = verified_members(folder)
            entry = 'rebuild.py' if module == 'figures' else 'review.py'
            if entry not in members:
                raise ValueError(f'Missing {module}/{entry}')
            files.update({f'{module}/{name}': path for name, path in members.items()})
        proof = HERE / 'math'
        if not proof.is_dir():
            proof = HERE.parent / 'math'
        for name in ['SOURCE_ORDER.md', 'check_source_order.py']:
            files['math/' + name] = proof / name
        if 'figures/bird_figure.py' not in files:
            files['figures/bird_figure.py'] = HERE / 'figures' / 'bird_figure.py'
            files['figures/clock_figure.py'] = HERE / 'figures' / 'clock_figure.py'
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
