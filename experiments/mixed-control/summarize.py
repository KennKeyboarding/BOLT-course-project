#!/usr/bin/env python3
"""Check full timing batches and summarize all prespecified comparisons."""
import argparse
import csv
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

from measure import COMPARISONS, INPUTS


def quantile(values, fraction):
    v = sorted(values)
    index = (len(v) - 1) * fraction
    left = int(index)
    return v[left] + (v[min(left + 1, len(v) - 1)] - v[left]) * (index - left)


def interval(values):
    rng = random.Random(20261204)
    estimates = [statistics.median(rng.choices(values, k=len(values))) for _ in range(10000)]
    return quantile(estimates, .025), quantile(estimates, .975)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--run-dir', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('batches', type=Path, nargs='+')
    a = p.parse_args()
    assert not a.out.exists(), 'Use a new output file'
    info = json.loads((a.run_dir / 'mechanism.json').read_text())
    summaries, total_checks, seen_batches = [], 0, set()
    for path in a.batches:
        metadata = json.loads(path.with_suffix('.json').read_text())
        assert metadata['batch'] not in seen_batches, 'A batch was supplied twice'
        seen_batches.add(metadata['batch'])
        assert metadata['comparisons'] == [list(row) for row in COMPARISONS]
        assert metadata['inputs'] == INPUTS
        assert metadata['all_output_checks_passed'] and metadata['binary_and_input_hashes_verified']
        groups, controls, warmups = defaultdict(list), defaultdict(list), set()
        rows = list(csv.DictReader(path.open()))
        for row in rows:
            assert int(row['batch']) == metadata['batch']
            assert int(row['rounds']) == metadata['rounds']
            assert int(row['checksum']) == info['datasets'][row['input']]['sum_once'] * metadata['rounds'] % (1 << 64)
            assert int(row['elapsed_ns']) > 0
            if row['phase'] == 'paired':
                groups[row['comparison'], row['input']].append(row)
            elif row['phase'] == 'same-binary':
                controls[row['comparison'], row['input']].append(row)
            else:
                assert row['phase'] == 'warmup'
                key = (row['input'], row['variant'], int(row['pair']))
                assert key not in warmups and int(row['position']) == 0 and row['comparison'] == 'none'
                warmups.add(key)
        versions = {v for _, baseline, variant in COMPARISONS for v in (baseline, variant)}
        assert warmups == {(name, version, warmup) for name in INPUTS for version in versions for warmup in range(3)}
        expected_groups = {(label, name) for label, _, _ in metadata['comparisons'] for name in metadata['inputs']}
        assert set(groups) == expected_groups
        for label, baseline, guarded in metadata['comparisons']:
            for name in metadata['inputs']:
                paired = defaultdict(dict)
                baseline_ns, guarded_ns = [], []
                for row in groups[label, name]:
                    pair = int(row['pair'])
                    index = COMPARISONS.index((label, baseline, guarded))
                    order = (baseline, guarded) if (pair + index + metadata['batch']) % 2 else (guarded, baseline)
                    assert int(row['position']) in (1, 2)
                    assert row['variant'] == order[int(row['position']) - 1]
                    assert row['variant'] not in paired[pair]
                    paired[pair][row['variant']] = int(row['elapsed_ns'])
                assert set(paired) == set(range(1, metadata['pairs_per_comparison_input'] + 1))
                changes = []
                for pair in sorted(paired):
                    assert set(paired[pair]) == {baseline, guarded}
                    first, second = paired[pair][baseline], paired[pair][guarded]
                    baseline_ns.append(first)
                    guarded_ns.append(second)
                    changes.append(100 * (second / first - 1))
                same = defaultdict(dict)
                for row in controls[label, name]:
                    assert row['variant'] == baseline
                    pair, pos = int(row['pair']), int(row['position'])
                    assert pos not in same[pair]
                    same[pair][pos] = int(row['elapsed_ns'])
                assert set(same) == set(range(8, metadata['pairs_per_comparison_input'] + 1, 8))
                assert all(set(v) == {1, 2} for v in same.values())
                noise = [abs(100 * (v[2] / v[1] - 1)) for v in same.values()]
                low, high = interval(changes)
                summaries.append({
                    'batch': metadata['batch'], 'comparison': label, 'input': name,
                    'baseline': baseline, 'variant': guarded, 'pairs': len(changes),
                    'same_text': info['layouts'][baseline]['text_dump_sha256'] == info['layouts'][guarded]['text_dump_sha256'],
                    'baseline_median_ms': statistics.median(baseline_ns) / 1e6,
                    'baseline_p25_ms': quantile(baseline_ns, .25) / 1e6,
                    'baseline_p75_ms': quantile(baseline_ns, .75) / 1e6,
                    'baseline_iqr_ms': (quantile(baseline_ns, .75) - quantile(baseline_ns, .25)) / 1e6,
                    'variant_median_ms': statistics.median(guarded_ns) / 1e6,
                    'variant_p25_ms': quantile(guarded_ns, .25) / 1e6,
                    'variant_p75_ms': quantile(guarded_ns, .75) / 1e6,
                    'variant_iqr_ms': (quantile(guarded_ns, .75) - quantile(guarded_ns, .25)) / 1e6,
                    'paired_change_pct': statistics.median(changes), 'ci95_low_pct': low, 'ci95_high_pct': high,
                    'aa_pairs': len(noise), 'aa_abs_median_pct': statistics.median(noise),
                    'aa_abs_max_pct': max(noise),
                })
        total_checks += len(rows)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open('w') as output:
        writer = csv.DictWriter(output, fieldnames=list(summaries[0]), lineterminator='\n')
        writer.writeheader()
        writer.writerows(summaries)
    print(f'{total_checks} output records checked; {len(summaries)} complete comparison summaries')


if __name__ == '__main__':
    main()
