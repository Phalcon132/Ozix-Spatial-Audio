#!/usr/bin/env python3
"""Build the stereo plugin and generate manifests for the runtime bundle."""
from pathlib import Path
import hashlib
import json
import os
import platform
import shlex
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / 'teknik'


def atomic_text(path, value):
    fd, name = tempfile.mkstemp(prefix='.build-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(value)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def runtime_files():
    for path in sorted(RUNTIME.rglob('*')):
        relative = path.relative_to(RUNTIME)
        if set(relative.parts) & {'sessions', '__pycache__'}:
            continue
        if path.is_file() and relative != Path('MANIFEST.json'):
            if path.is_symlink():
                raise RuntimeError(f'Symbolic link in runtime bundle: {relative}')
            yield path


def build():
    if platform.system() != 'Linux' or platform.machine().lower() not in {'x86_64', 'amd64'}:
        raise RuntimeError('The current native plugin targets x86-64 Linux.')
    compiler = shlex.split(os.environ.get('CC', 'cc'))
    for source in ('ozix_limiter', 'ozix_music_limiter'):
        destination = RUNTIME / ('lib/linux-x86_64/lib' + source + '.so')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='ozix-build-') as temporary:
            output = Path(temporary) / destination.name
            subprocess.run(compiler + ['-O2', '-std=c11', '-shared', '-fPIC',
                           '-ffp-contract=off', '-fno-fast-math',
                           str(RUNTIME / 'source' / (source + '.c')), '-lm', '-o', str(output)], check=True)
            fd, staging = tempfile.mkstemp(prefix='.plugin-', dir=destination.parent)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(output.read_bytes())
                os.replace(staging, destination)
            finally:
                Path(staging).unlink(missing_ok=True)
    files = list(runtime_files())
    manifest = {'schema': 1, 'files': {str(p.relative_to(RUNTIME)): digest(p) for p in files}}
    atomic_text(RUNTIME / 'MANIFEST.json', json.dumps(manifest, indent=2) + '\n')
    files.extend([RUNTIME / 'MANIFEST.json', ROOT / 'run.py', ROOT / 'install.py'])
    manifest = {'schema': 1, 'files': {str(p.relative_to(ROOT)): digest(p) for p in files}}
    atomic_text(ROOT / 'MANIFEST.json', json.dumps(manifest, indent=2) + '\n')
    print('Stereo limiter built. Runtime manifests generated.')


if __name__ == '__main__':
    build()
