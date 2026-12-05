#!/usr/bin/env python3
"""Offline verification and measurement entry point for the local revision image."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from check_revision_results import elf_text

COURSE = Path('/opt/course')
BOLT = Path('/opt/bolt/modified/bin/llvm-bolt')


def run(args, **kwargs):
    return subprocess.check_output(list(map(str, args)), text=True,
                                   stderr=subprocess.STDOUT, **kwargs)


def copy_case(case, out):
    target = out / case
    shutil.copytree(COURSE / 'revision' / case, target)
    return target


def verify(out):
    outputs = []
    micro = run([sys.executable, COURSE / 'scripts/experiment.py', 'verify', '--out', out / 'micro'])
    (out / 'micro.log').write_text(micro)
    real = copy_case('real-zlib', out)
    meta = json.loads((real / 'inputs.json').read_text())
    for rel, expected in json.loads((real / 'hashes.json').read_text()).items():
        assert hashlib.sha256((real / rel).read_bytes()).hexdigest() == expected, rel
    # Collect the two training modes separately again. The original saved
    # profiles remain the fixed inputs for the exact layout reproduction below.
    instrumented = real / 'recollected-instrumented'
    dump = real / 'recollected.fdata'
    (real / 'recollect.log').write_text(run([
        BOLT, real / 'zbench', '--instrument', '-o', instrumented,
        f'--instrumentation-file={dump}', f'--instrumentation-binpath={instrumented}']))
    for name in ['train-a', 'train-b']:
        info = meta[name]
        expected = f"input={info['size']} compressed={info['compressed']} rounds=1 hash_sum={info['hash']}\n"
        assert run([instrumented, real / 'inputs' / name, 1]) == expected
        target = real / (name + '-recollected.fdata')
        dump.rename(target)
        assert target.stat().st_size > 0
        outputs.append({'case': 'recollect', 'input': name,
                        'profile_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                        'matches_saved': target.read_bytes() == (real / (name + '.fdata')).read_bytes()})
    for binary in sorted((real / 'variants').iterdir()):
        for name, info in meta.items():
            expected = f"input={info['size']} compressed={info['compressed']} rounds=1 hash_sum={info['hash']}\n"
            assert run([binary, real / 'inputs' / name, 1]) == expected
            outputs.append({'case': 'zlib', 'variant': binary.name, 'input': name, 'output': expected.strip()})
    # Re-run the optimizer inside this fresh container, with the same raw input
    # and per-group profiles. Check code, not ELF metadata or build paths.
    for direction, other in [('a', 'b'), ('b', 'a')]:
        for enabled, mode in [(0, 'single'), (1, 'guard')]:
            variant = f'{mode}-{direction}'
            binary = real / ('rebuilt-' + variant)
            log = run([BOLT, real / 'zbench', '-o', binary,
                       f'--data={real / ("train-" + direction + ".fdata")}',
                       '--reorder-blocks=ext-tsp', '--tsp-threshold=0',
                       '--reorder-functions=none', '--split-functions=0',
                       '--no-threads', '--verify-cfg',
                       f'--reorder-blocks-profile-agreement={enabled}',
                       f'--reorder-blocks-agreement-profile={real / ("train-" + other + ".fdata")}'])
            (real / ('rebuilt-' + variant + '.log')).write_text(log)
            assert elf_text(binary) == elf_text(real / 'variants' / variant), variant
            outputs.append({'case': 'rebuild', 'variant': variant, 'text_equal': True})
        # A complex-program non-target check: with only one profile, enabling
        # the guard must explicitly fall back to the ordinary layout.
        fallback = real / ('single-profile-fallback-' + direction)
        log = run([BOLT, real / 'zbench', '-o', fallback,
                   f'--data={real / ("train-" + direction + ".fdata")}',
                   '--reorder-blocks=ext-tsp', '--tsp-threshold=0',
                   '--reorder-functions=none', '--split-functions=0',
                   '--no-threads', '--verify-cfg', '--reorder-blocks-profile-agreement'])
        (real / ('single-profile-fallback-' + direction + '.log')).write_text(log)
        assert 'inactive' in log
        assert elf_text(fallback) == elf_text(real / 'variants' / ('single-' + direction))
        for name, info in meta.items():
            expected = f"input={info['size']} compressed={info['compressed']} rounds=1 hash_sum={info['hash']}\n"
            assert run([fallback, real / 'inputs' / name, 1]) == expected
            outputs.append({'case': 'single-profile-fallback', 'primary': direction,
                            'input': name, 'text_equal': True, 'output': expected.strip()})
    mixed = copy_case('mixed-control', out)
    info = json.loads((mixed / 'mechanism.json').read_text())
    for name, value in info['datasets'].items():
        assert hashlib.sha256((mixed / (name + '.bin')).read_bytes()).hexdigest() == value['sha256']
    for variant, details in info['layouts'].items():
        binary = mixed / variant
        assert hashlib.sha256(binary.read_bytes()).hexdigest() == details['sha256']
        for name, value in info['datasets'].items():
            expected = f"sum={value['sum_once'] * 3 % (1 << 64)}\n"
            assert run([binary, mixed / (name + '.bin'), 3]) == expected
            outputs.append({'case': 'mixed', 'variant': variant, 'input': name, 'output': expected.strip()})
    (out / 'revision-checks.json').write_text(json.dumps(outputs, indent=2) + '\n')
    print(f'Verified original microbenchmarks and {len(outputs)} revision checks; four zlib layouts rebuilt identically.')


def benchmark(case, out, confirmation=False):
    data = copy_case(case, out)
    code = COURSE / 'experiments' / case
    if case == 'real-zlib':
        runner = code / ('confirm.py' if confirmation else 'run.py')
        if confirmation:
            confirmed = out / 'confirmation'
            subprocess.run([sys.executable, runner, 'prepare', '--base', data,
                            '--out', confirmed], check=True)
            data = confirmed
        else:
            (data / 'summary.json').rename(data / 'source-summary.json')
        for batch in (1, 2):
            subprocess.run([sys.executable, runner, 'measure', '--out', data,
                            '--batch', str(batch)], check=True)
            if batch == 1:
                time.sleep(65)
    else:
        for batch in (1, 2):
            subprocess.run([sys.executable, code / 'measure.py', '--run-dir', data,
                            '--out', data / f'batch-{batch}.csv', '--batch', str(batch)], check=True)
            if batch == 1:
                time.sleep(65)
        subprocess.run([sys.executable, code / 'summarize.py', '--run-dir', data,
                        '--out', data / 'summary.csv', data / 'batch-1.csv', data / 'batch-2.csv'], check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=['verify', 'bench-zlib', 'bench-zlib-confirm', 'bench-mixed'])
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    assert not any(args.out.iterdir()), 'Use an empty result directory; previous results are retained.'
    if args.action == 'verify':
        verify(args.out)
    else:
        benchmark('mixed-control' if args.action == 'bench-mixed' else 'real-zlib',
                  args.out, args.action == 'bench-zlib-confirm')


if __name__ == '__main__':
    main()
