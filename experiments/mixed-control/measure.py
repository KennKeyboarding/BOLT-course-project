#!/usr/bin/env python3
"""One independently scheduled batch; never runs during prepare or regression tests."""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

COMPARISONS = [
    ('primary-a-toggle', 'a-off', 'a-on'),
    ('primary-b-toggle', 'b-off', 'b-on'),
    ('lost-second-opportunity', 'b-off', 'a-on'),
    ('versus-no-reorder', 'none-a', 'a-on'),
    ('versus-merged', 'merged', 'a-on'),
]
INPUTS = ['test-original-first', 'test-alternate-first', 'test-second-reversed']


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--run-dir', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--batch', required=True, type=int)
    p.add_argument('--pairs', type=int, default=16)
    p.add_argument('--rounds', type=int, default=1000)
    a = p.parse_args()
    assert a.pairs >= 8 and a.pairs % 2 == 0 and a.rounds > 0
    assert not a.out.exists(), 'Retain earlier batches; use a new output path'
    a.out.parent.mkdir(parents=True, exist_ok=True)
    info = json.loads((a.run_dir / 'mechanism.json').read_text())
    comparisons = COMPARISONS
    assert all(name in info['layouts'] for _, baseline, variant in comparisons
               for name in (baseline, variant)), 'Prepare all controls, including merged, before formal timing'
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    start = datetime.now(timezone(timedelta(hours=8))).isoformat()
    versions = sorted(set(v for _, x, y in comparisons for v in (x, y)))

    def verify_files():
        for name in versions:
            assert hashlib.sha256((a.run_dir / name).read_bytes()).hexdigest() == info['layouts'][name]['sha256']
        for name in INPUTS:
            assert hashlib.sha256((a.run_dir / (name + '.bin')).read_bytes()).hexdigest() == info['datasets'][name]['sha256']
    verify_files()
    with a.out.open('w') as output:
        writer = csv.writer(output, lineterminator='\n')
        writer.writerow(['phase', 'batch', 'pair', 'comparison', 'input', 'position',
                         'variant', 'rounds', 'elapsed_ns', 'checksum'])
        def run(phase, pair, label, name, position, variant):
            expected = info['datasets'][name]['sum_once'] * a.rounds % (1 << 64)
            tick = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
            got = subprocess.check_output([a.run_dir / variant, a.run_dir / (name + '.bin'), str(a.rounds)], timeout=120)
            ns = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - tick
            assert got == f'sum={expected}\n'.encode()
            writer.writerow([phase, a.batch, pair, label, name, position, variant, a.rounds, ns, expected])
            output.flush()
        for warmup in range(3):
            for name in INPUTS:
                for variant in versions:
                    run('warmup', warmup, 'none', name, 0, variant)
        for pair in range(1, a.pairs + 1):
            sequence = comparisons if pair % 2 else comparisons[::-1]
            for label, baseline, guarded in sequence:
                for name in (INPUTS if pair % 2 else INPUTS[::-1]):
                    modes = (baseline, guarded) if (pair + comparisons.index((label, baseline, guarded)) + a.batch) % 2 else (guarded, baseline)
                    for position, variant in enumerate(modes, 1):
                        run('paired', pair, label, name, position, variant)
                    if pair % 8 == 0:
                        for position in (1, 2):
                            run('same-binary', pair, label, name, position, baseline)
            if pair % 4 == 0:
                print(f'Batch {a.batch}: completed pair rounds {pair}/{a.pairs} for all comparisons and inputs', flush=True)
    verify_files()
    metadata = {'batch': a.batch, 'cpu': cpu, 'started_beijing': start,
                'finished_beijing': datetime.now(timezone(timedelta(hours=8))).isoformat(),
                'pairs_per_comparison_input': a.pairs, 'rounds': a.rounds,
                'comparisons': comparisons, 'inputs': INPUTS,
                'clock': 'CLOCK_MONOTONIC_RAW', 'all_output_checks_passed': True,
                'measurement_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'binary_and_input_hashes_verified': True}
    a.out.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n')
    print(json.dumps(metadata, indent=2))

if __name__ == '__main__':
    main()
