"""Verify archived inputs, rerun the decision policies and reanalyze the measured clocks."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic

import replay


HERE = Path(__file__).resolve().parent
MEASUREMENT_PANELS = ('bird', 'systems', 'appendices')


def verify(folder, manifest):
    for line in manifest.read_text().splitlines():
        checksum, name = line.split('  ', 1)
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != checksum:
            raise ValueError(f'Checksum mismatch in {name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path, help='empty output directory')
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument('--scheduling-only', '--section5-only', dest='scheduling_only', action='store_true',
                        help='rebuild the contract-order and GradeSQL comparisons in Section 4 and Appendix B')
    subset.add_argument('--measurement-panels-only', action='store_true',
                        help='rebuild the BIRD engines and judge, system experiments and appendix checks')
    subset.add_argument('--upstream-candidates-only', '--public-sources-only', action='store_true',
                        help='historical policy replay restricted to publisher-released candidate strings')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        parser.error('choose an empty output directory')
    observed = HERE / 'measurements'
    if not (observed / 'SHA256SUMS').is_file():
        observed = HERE.parent / 'preprint' / 'anc'
    if (HERE/'SHA256SUMS').is_file():
        verify(HERE,HERE/'SHA256SUMS')
    verify(observed, observed / 'SHA256SUMS')
    verify(HERE, HERE / 'TAPE_SHA256SUMS')
    started = monotonic()
    if args.scheduling_only:
        folder = HERE / 'new' / 'section5'
        if not (folder / 'review.py').is_file():
            parser.error('the historical-only archive does not include the scheduling analysis')
        subprocess.run([sys.executable, str(folder / 'review.py'), '--output', str(args.output.resolve())], check=True)
        return
    panels = HERE / 'measurements'
    if args.measurement_panels_only:
        if any(not (panels / name / 'review.py').is_file() for name in MEASUREMENT_PANELS):
            parser.error('use the full reviewer ZIP for the measurement panels')
        run_measurement_panels(panels, args.output)
        return
    print('Replaying observed pools and comparing every operation bill ...', flush=True)
    result = replay.run(observed, upstream_only=args.upstream_candidates_only)
    (args.output/'replayed-bills.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    if args.upstream_candidates_only:
        print(json.dumps(result, indent=2, sort_keys=True))
        print('Historical policy bills for upstream-released candidate pools only.')
        return
    print('Recomputing reported statistics, full-cache score minima and service clocks ...', flush=True)
    with (args.output/'summary.json').open('w') as f:
        subprocess.run([sys.executable, str(observed/'reproduce.py')],stdout=f,check=True)
    for name in ['lever-cuda', 'gradesql', 'gradesql-7b', 'lever-5080', 'spider2-extension', 'tableqa-extension', 'third-vote', 'bird-purchase-order', 'bird-position', 'lever-cache-purchase', 'bird-vote-transfer', 'dpc-cross-generator', 'section5', 'snapshot-audit']:
        folder = HERE/'new'/name
        if folder.exists():
            destination = args.output/name
            destination.mkdir()
            print(f'Running {name} ...', flush=True)
            subprocess.run([sys.executable,str(folder/'review.py'),'--output',str(destination.resolve())],
                           cwd=folder,check=True)
    proof = HERE / 'math' / 'check_source_order.py'
    if not proof.is_file():
        proof = HERE.parent / 'math' / 'check_source_order.py'
    if proof.is_file():
        print('Checking the source-order proposition and its 120 historical requests ...', flush=True)
        subprocess.run([sys.executable, str(proof), '--output', str(args.output/'source-order.json')], check=True)
    if any((panels / name / 'review.py').is_file() for name in MEASUREMENT_PANELS):
        run_measurement_panels(panels, args.output)
    print(json.dumps(result,indent=2,sort_keys=True))
    print(f'Completed in {monotonic()-started:.1f} s; JSON written to {args.output}.')


def run_measurement_panels(panels, output):
    for name in MEASUREMENT_PANELS:
        print(f'Rebuilding measurement panel: {name}', flush=True)
        script = panels / name / 'review.py'
        subprocess.run([sys.executable, str(script), '--output', str((output / name).resolve())],
                       cwd=script.parent, check=True)


if __name__ == '__main__':
    main()
