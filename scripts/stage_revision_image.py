#!/usr/bin/env python3
"""Create a small, explicit Docker build context from verified local artifacts."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--context', type=Path, required=True)
    p.add_argument('--build', type=Path, required=True,
                   help='Clean LLVM build root containing build/ and upstream-bin/')
    p.add_argument('--zlib', type=Path, required=True)
    p.add_argument('--mixed', type=Path, required=True)
    a = p.parse_args()
    a.context.mkdir(parents=True, exist_ok=True)
    assert not any(a.context.iterdir()), 'Use an empty context'

    def cp(src, rel):
        target = a.context / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        else:
            shutil.copy2(src, target)

    cp(ROOT / 'Dockerfile.revision', 'Dockerfile')
    cp(a.build / 'upstream-bin/llvm-bolt', 'bolt/upstream/bin/llvm-bolt')
    cp(a.build / 'upstream-bin/merge-fdata', 'bolt/upstream/bin/merge-fdata')
    cp(a.build / 'build/bin/llvm-bolt', 'bolt/modified/bin/llvm-bolt')
    cp(a.build / 'build/lib/libbolt_rt_instr.a', 'bolt/modified/lib/libbolt_rt_instr.a')
    for f in ['scripts', 'docs', 'patches']:
        cp(ROOT / f, 'course/' + f)
    cp(ROOT / 'patches/fallthrough-profile-agreement.patch', 'course/fallthrough-profile-agreement.patch')
    cp(ROOT / 'results/revision/bolt-tests.log', 'course/bolt-tests.log')
    cp(ROOT / 'results/revision/toolchain.txt', 'course/revision-toolchain.txt')
    for case in ['real-zlib', 'mixed-control']:
        for item in (ROOT / 'experiments' / case).iterdir():
            if item.name in ('results', 'confirmation', '__pycache__') or item.name.endswith('.pyc'):
                continue
            cp(item, 'course/experiments/' + case + '/' + item.name)
    for name in ['zbench', 'variants', 'inputs', 'inputs.json', 'rounds.json', 'hashes.json',
                 'plan.json', 'train-a.fdata', 'train-b.fdata', 'merged.fdata',
                 'checks.csv', 'environment.json', 'summary.json', 'calibration.json']:
        cp(a.zlib / name, 'course/revision/real-zlib/' + name)
    mixed_meta = json.loads((a.mixed / 'mechanism.json').read_text())
    needed = ['mechanism.json', 'input'] + list(mixed_meta['layouts'])
    needed += [name + '.bin' for name in mixed_meta['datasets']]
    needed += ['train-a.fdata', 'train-b.fdata', 'merged.fdata']
    for name in dict.fromkeys(needed):
        cp(a.mixed / name, 'course/revision/mixed-control/' + name)
    manifest = {str(f.relative_to(a.context)): hashlib.sha256(f.read_bytes()).hexdigest()
                for f in sorted(a.context.rglob('*')) if f.is_file()}
    (a.context / 'course/image-input-hashes.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'Staged {len(manifest)} files at {a.context}')


if __name__ == '__main__':
    main()
