#!/usr/bin/env python3
"""Offline consistency checks; no ARM ELF execution and no compiler needed."""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from prepare import code_facts, counts, dataset, parse_branches

SPECIFICATIONS = [
    ('train-a', 20000, 60, 95, 2026120401),
    ('train-b', 20000, 40, 90, 2026120402),
    ('test-original-first', 80000, 45, 93, 2026120411),
    ('test-alternate-first', 80000, 80, 93, 2026120412),
    ('test-second-reversed', 80000, 45, 15, 2026120413),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--prepared', type=Path, required=True)
    p.add_argument('--summary', type=Path)
    p.add_argument('--batches', type=Path, nargs='*', default=[])
    a = p.parse_args()
    assert (a.summary is not None) == bool(a.batches)
    info = json.loads((a.prepared / 'mechanism.json').read_text())
    manifest = a.prepared / 'SHA256SUMS'
    if manifest.exists():
        for line in manifest.read_text().splitlines():
            expected, name = line.split('  ', 1)
            assert hashlib.sha256((a.prepared / name).read_bytes()).hexdigest() == expected, name
    for name, expected in info['source_files_sha256'].items():
        assert hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() == expected, name
    checked_runtime, omitted_runtime = [], []

    def runtime_hash(name, expected):
        path = a.prepared / name
        if path.exists():
            assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
            checked_runtime.append(name)
        else:
            omitted_runtime.append(name)

    assert set(info['datasets']) == {s[0] for s in SPECIFICATIONS}
    assert set(info['layouts']) == {'a-upstream', 'a-off', 'a-on', 'b-upstream', 'b-off', 'b-on', 'none-a', 'none-b', 'merged'}
    with tempfile.TemporaryDirectory(prefix='mixed-control-verify-') as tmp:
        for name, n, first, second, seed in SPECIFICATIONS:
            rebuilt = dataset(Path(tmp) / (name + '.bin'), n, first, second, seed)
            assert rebuilt == info['datasets'][name], name
            runtime_hash(name + '.bin', info['datasets'][name]['sha256'])
            if name.startswith('train-'):
                fdata = a.prepared / (name + '.fdata')
                assert hashlib.sha256(fdata.read_bytes()).hexdigest() == info['profiles'][name]['sha256']
                edges = counts(fdata)
                assert edges[0, 20] == n * first // 100
                assert edges[0, 4] == n * (100 - first) // 100
                assert edges[32, 48] == n * second // 100
                assert edges[32, 36] == n * (100 - second) // 100
                assert {f'{x:x}->{y:x}': value for (x, y), value in edges.items()} == info['profiles'][name]['edges']
        assert code_facts(a.prepared / 'input.dis') == info['original_code']
        runtime_hash('input', info['input_elf_sha256'])
        assert parse_branches((a.prepared / 'input.dis').read_text()) == info['original']
        for variant, evidence in info['layouts'].items():
            runtime_hash(variant, evidence['sha256'])
            assert code_facts(a.prepared / (variant + '.dis')) == evidence['code']
            assert parse_branches((a.prepared / (variant + '.dis')).read_text()) == evidence['fallthrough']
            if 'statistic' in evidence and evidence['statistic'] is not None:
                assert evidence['statistic'] in (a.prepared / (variant + '.log')).read_text().splitlines()
            dump = a.prepared / (variant + '.text.txt')
            assert hashlib.sha256(dump.read_bytes()).hexdigest() == evidence['text_dump_sha256']
        for direction in ('a', 'b'):
            assert (a.prepared / (direction + '-upstream.text.txt')).read_bytes() == (a.prepared / (direction + '-off.text.txt')).read_bytes()
            assert info['upstream_off_text_equal'][direction]
        assert (a.prepared / 'none-a.text.txt').read_bytes() == (a.prepared / 'none-b.text.txt').read_bytes()
        assert info['none_a_b_text_equal']
        for key, left, right in [('a_on_none_text_equal', 'a-on', 'none-a'), ('b_on_off_text_equal', 'b-on', 'b-off')]:
            assert info[key] == ((a.prepared / (left + '.text.txt')).read_bytes() == (a.prepared / (right + '.text.txt')).read_bytes())
        expected = {(name, 'instrumented', 1) for name in ('train-a', 'train-b')}
        expected.update((name, version, 3) for name in info['datasets'] if name.startswith('test-')
                        for version in ('input', *info['layouts']))
        checks = list(csv.DictReader((a.prepared / 'checks.csv').open()))
        actual = [(r['input'], r['variant'], int(r['repetitions'])) for r in checks]
        assert len(actual) == len(set(actual)) and set(actual) == expected
        for row in checks:
            assert int(row['checksum']) == info['datasets'][row['input']]['sum_once'] * int(row['repetitions']) % (1 << 64)
        if a.batches:
            assert len(a.batches) == 2, 'Keep both independent formal batches'
            script_sha = hashlib.sha256(Path(__file__).with_name('measure.py').read_bytes()).hexdigest()
            for batch in a.batches:
                assert json.loads(batch.with_suffix('.json').read_text())['measurement_script_sha256'] == script_sha
            recomputed = Path(tmp) / 'summary.csv'
            subprocess.run([sys.executable, Path(__file__).with_name('summarize.py'), '--run-dir', a.prepared,
                            '--out', recomputed, *a.batches], check=True)
            assert recomputed.read_text() == a.summary.read_text(), 'Stored summary differs from recomputation'
    print(f'PASS: 5 regenerated inputs, 2 training profiles, 9 layout artifacts, {len(checks)} preparation checks')
    if a.batches:
        print('PASS: both complete formal timing matrices, checksums, AB/BA order and recomputed summary')
    print(f'Runtime files: {len(checked_runtime)} present files matched SHA-256; {len(omitted_runtime)} omitted files were not checked.')
    if omitted_runtime:
        print('Omitted from this evidence set: ' + ', '.join(omitted_runtime))
    print('Offline verification confirms artifact consistency; it does not rerun ARM binaries or prove speedup.')


if __name__ == '__main__':
    main()
