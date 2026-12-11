"""Build the portable ZIP from the checksummed public payload only."""
import argparse
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path, help='new archive path')
    archive = parser.parse_args().archive
    files = {'SHA256SUMS': (HERE / 'SHA256SUMS').read_bytes()}
    for row in files['SHA256SUMS'].decode().splitlines():
        expected, name = row.split('  ', 1)
        path = HERE / name
        if (name in files or name == 'reviewer-artifact.zip'
                or any(p.startswith('.') for p in Path(name).parts)
                or path.resolve() != path or not path.is_relative_to(HERE)
                or path.relative_to(HERE).as_posix() != name):
            raise ValueError(f'Unexpected member {name}')
        files[name] = path.read_bytes()
        if sha256(files[name]).hexdigest() != expected:
            raise ValueError(f'Checksum mismatch in {name}')
    archive.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(archive, 'x') as out:
        for name, blob in sorted(files.items()):
            info = ZipInfo(name, date_time=(2026, 12, 11, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            out.writestr(info, blob, compress_type=ZIP_DEFLATED, compresslevel=9)
    print(f'{len(files)} files, {archive.stat().st_size} bytes, SHA-256 {sha256(archive.read_bytes()).hexdigest()}')


if __name__ == '__main__':
    main()
