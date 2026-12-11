"""Verify the public archive and rebuild the reported comparisons without a GPU."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic

sys.dont_write_bytecode = True
import replay

HERE = Path(__file__).resolve().parent
PANELS = ('gradesql-7b', 'spider2-extension', 'tableqa-extension', 'third-vote',
          'bird-purchase-order', 'bird-position', 'bird-vote-transfer',
          'dpc-cross-generator', 'snapshot-audit')


def verify(folder, manifest):
    for row in (folder / manifest).read_text().splitlines():
        digest, name = row.split('  ', 1)
        target = folder / name
        if (not target.resolve().is_relative_to(folder) or target.is_symlink()
                or hashlib.sha256(target.read_bytes()).hexdigest() != digest):
            raise ValueError(f'Checksum mismatch in {name}')


def run(script, destination):
    print(f'Replaying {script.parent.relative_to(HERE)} ...', flush=True)
    subprocess.run([sys.executable, '-B', str(script), '--output', str(destination)],
                   cwd=script.parent, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='new or empty directory')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--a100-only', action='store_true', help='A100 modules plus linked gold and figure checks')
    mode.add_argument('--measurement-panels-only', action='store_true',
                      help='A100, WAN, voting orders, approximation and result shapes')
    mode.add_argument('--upstream-candidates-only', '--public-sources-only', action='store_true',
                      help='historical replay on publisher-released candidate pools')
    args = parser.parse_args()
    if not __debug__ or sys.version_info < (3, 11):
        parser.error('Use Python 3.11+ with assertions enabled.')
    started = monotonic()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error('choose a new or empty output directory')
    print('Checking input hashes ...', flush=True)
    for manifest in ('SHA256SUMS', 'TAPE_SHA256SUMS'):
        verify(HERE, manifest)
    observed = HERE / 'measurements'
    if not args.upstream_candidates_only:
        (out / 'a100').mkdir()
        for name in ('pointwise', 'engines', 'judges', 'quality', 'pairwise'):
            run(HERE / 'a100' / name / 'replay.py', out / 'a100' / (name + '.json'))
        subprocess.run([sys.executable, '-B', str(HERE / 'figures/check_data.py'),
                        str(out / 'a100')], check=True)
        if not args.a100_only:
            for name in ('systems', 'appendices'):
                run(observed / name / 'review.py', out / name)
            order = (out / 'systems/schedules/vote-summary.csv').read_bytes()
            if order != (observed / 'systems/vote-order.csv').read_bytes():
                raise ValueError('Vote-order table differs from the released table')
    if not (args.a100_only or args.measurement_panels_only):
        print('Reconstructing historical paired bills ...', flush=True)
        result = replay.run(observed, upstream_only=args.upstream_candidates_only)
        (out / 'replayed-bills.json').write_text(json.dumps(result, indent=2, sort_keys=True)+'\n')
        if not args.upstream_candidates_only:
            with (out / 'summary.json').open('w') as stream:
                subprocess.run([sys.executable, '-B', str(observed / 'reproduce.py')],
                               stdout=stream, check=True)
            for name in PANELS:
                (out / name).mkdir()
                run(HERE / 'new' / name / 'review.py', out / name)
            subprocess.run([sys.executable, '-B', str(HERE / 'paper_tables.py'), str(out)], check=True)
        print(json.dumps(result, indent=2, sort_keys=True))
    print(f'Completed in {monotonic()-started:.1f} s. Results in {out}.')


if __name__ == '__main__':
    main()
