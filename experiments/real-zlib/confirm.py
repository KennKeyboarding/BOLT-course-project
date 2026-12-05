#!/usr/bin/env python3
"""One preplanned uniform 5x confirmation; frozen original runner remains unchanged."""
import argparse
import csv
import importlib.util
import json
import os
import platform
import shutil
import statistics
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('real_zlib_base', HERE / 'run.py')
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
FACTOR = 5


def prepare(args):
    source, out = args.base.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    assert not any(out.iterdir()), 'confirmation requires empty output directory'
    source_plan = json.loads((source/'plan.json').read_text())
    assert source_plan['script_sha256'] == base.sha(HERE/'run.py')
    assert source_plan['driver_sha256'] == base.sha(HERE/'driver.c')
    hashes = json.loads((source / 'hashes.json').read_text())
    assert len(hashes) == 19
    for name, expected in hashes.items():
        assert base.sha(source/name) == expected, name
        (out/name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source/name, out/name)
    for name in ['hashes.json', 'inputs.json', 'checks.csv', 'environment.json']:
        shutil.copy2(source/name, out/name)
    for name in ['plan.json', 'summary.json', 'rounds.json', 'calibration.json']:
        shutil.copy2(source/name, out/('source-'+name))
    original = json.loads((source/'rounds.json').read_text())
    base.save(out/'rounds.json', {key: value*FACTOR for key, value in original.items()})
    base.save(out/'plan.json', {
        'mode': 'uniform-length-confirmation', 'factor': FACTOR,
        'metadata_sha256': {name: base.sha(out/name) for name in ['inputs.json','hashes.json','rounds.json','source-plan.json','source-summary.json','source-rounds.json','source-calibration.json']},
        'confirmation_plan_sha256': base.sha(HERE/'CONFIRMATION_PLAN.md'),
        'script_sha256': base.sha(HERE/'confirm.py'),
        'base_script_sha256': base.sha(HERE/'run.py'),
        'driver_sha256': base.sha(HERE/'driver.c'),
        'source_summary_sha256': base.sha(source/'summary.json'),
        'source_plan_sha256': base.sha(source/'plan.json'),
        'source_rounds_sha256': base.sha(source/'rounds.json'),
        'source_hashes_sha256': base.sha(source/'hashes.json'),
        'revision': base.REV, 'tests': base.TESTS, 'variants': base.VARIANTS,
        'prepared_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'source_directory': str(source),
        'aa_checkpoints': [4, 8, 12], 'aa_variant': 'single-a'
    })
    print('Prepared unchanged artifacts with uniformly 5x repetitions', flush=True)


def summary(out):
    base.summary(out)
    rows = list(csv.DictReader((out/'noise.csv').open()))
    lookup = {(int(r['batch']), int(r['checkpoint']), r['input'], r['side']): int(r['elapsed_ns']) for r in rows}
    data = {}
    for name in base.TESTS:
        pairs = [100*(lookup[(b, r, name, 'second')]/lookup[(b, r, name, 'first')]-1)
                 for b in (1, 2) for r in (4, 8, 12)]
        data[name] = dict(base.stats(pairs), minimum=min(pairs), maximum=max(pairs), pairs=len(pairs))
    base.save(out/'noise-summary.json', {
        'paired_percent': data,
        'note': 'Identical single-a binary, second/first adjacent timing ratios. '
                'Six pairs per input are diagnostic only, not a proof of equivalence or a minimum detectable effect.'
    })


def measure(args):
    out = args.out.resolve()
    assert args.batch in (1, 2)
    meta = json.loads((out/'inputs.json').read_text())
    rounds = json.loads((out/'rounds.json').read_text())
    hashes = json.loads((out/'hashes.json').read_text())
    plan = json.loads((out/'plan.json').read_text())
    assert plan['factor'] == FACTOR
    source_rounds = json.loads((out/'source-rounds.json').read_text())
    assert rounds == {name: n*FACTOR for name,n in source_rounds.items()}
    for name, expected in plan['metadata_sha256'].items():
        assert base.sha(out/name) == expected, name
    assert plan['script_sha256'] == base.sha(HERE/'confirm.py')
    assert plan['base_script_sha256'] == base.sha(HERE/'run.py')
    assert plan['confirmation_plan_sha256'] == base.sha(HERE/'CONFIRMATION_PLAN.md')
    for name, expected in hashes.items():
        assert base.sha(out/name) == expected, name
    initial_affinity = sorted(os.sched_getaffinity(0))
    cpu = min(initial_affinity)
    os.sched_setaffinity(0, {cpu})
    statepath = out/'measurement-state.json'
    state = json.loads(statepath.read_text()) if statepath.exists() else {}
    assert f'batch{args.batch}_start_epoch' not in state, 'Do not append to a partial or completed batch'
    if args.batch == 2:
        assert time.time()-state['batch1_end_epoch'] >= 60, 'Wait >=60s between batches'
    csvpath, noisepath = out/'timings.csv', out/'noise.csv'
    assert (not csvpath.exists() and not noisepath.exists()) if args.batch == 1 else (csvpath.exists() and noisepath.exists())
    state.update({f'batch{args.batch}_start_epoch': time.time(),
                  f'batch{args.batch}_initial_affinity': initial_affinity,
                  f'batch{args.batch}_effective_affinity': sorted(os.sched_getaffinity(0)),
                  f'batch{args.batch}_platform': platform.platform(),
                  f'batch{args.batch}_python': platform.python_version(),
                  f'batch{args.batch}_cpu': cpu})
    base.save(statepath, state)
    mode = 'w' if args.batch == 1 else 'a'
    with csvpath.open(mode, newline='') as f, noisepath.open(mode, newline='') as nf:
        w, nw = csv.writer(f, lineterminator='\n'), csv.writer(nf, lineterminator='\n')
        if args.batch == 1:
            w.writerow(['phase','batch','round','input','position','variant','repetitions','elapsed_ns','verified_output'])
            nw.writerow(['batch','checkpoint','input','side','variant','repetitions','elapsed_ns','verified_output'])
        def one(phase, r, name, pos, variant):
            ns, line = base.timed(out/'variants'/variant, out/'inputs'/name, rounds[name], base.expected_line(meta[name], rounds[name]))
            w.writerow([phase, args.batch, r, name, pos, variant, rounds[name], ns, line])
            f.flush()
        for warm in range(2):
            for name in base.TESTS:
                for pos, variant in enumerate(base.VARIANTS):
                    one('warmup', warm, name, pos, variant)
        for r in range(12):
            names = base.TESTS[r%4:] + base.TESTS[:r%4]
            for name in names:
                shift = (r+base.TESTS.index(name)+args.batch-1) % len(base.VARIANTS)
                order = base.VARIANTS[shift:] + base.VARIANTS[:shift]
                if r >= 6:
                    order = order[::-1]
                for pos, variant in enumerate(order):
                    one('measure', r, name, pos, variant)
            if r+1 in (4, 8, 12):
                for name in base.TESTS:
                    for side in ('first', 'second'):
                        ns, line = base.timed(out/'variants'/'single-a', out/'inputs'/name, rounds[name], base.expected_line(meta[name], rounds[name]))
                        nw.writerow([args.batch, r+1, name, side, 'single-a', rounds[name], ns, line])
                        nf.flush()
            print('confirmation batch', args.batch, 'round', r+1, 'complete', flush=True)
    for name, expected in hashes.items():
        assert base.sha(out/name) == expected, name
    state[f'batch{args.batch}_end_epoch'] = time.time()
    base.save(statepath, state)
    if args.batch == 2:
        summary(out)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'measure', 'summary'])
    parser.add_argument('--base', type=Path, default=HERE/'results')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--batch', type=int, default=1)
    args = parser.parse_args()
    {'prepare': prepare, 'measure': measure, 'summary': lambda a: summary(a.out)}[args.action](args)


if __name__ == '__main__':
    main()
