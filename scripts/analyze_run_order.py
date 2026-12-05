#!/usr/bin/env python3
"""Describe execution-order sensitivity using saved CSVs; never run a benchmark."""
import argparse
import ast
import csv
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / 'experiments/real-zlib'
COMPARISONS = [('guard-a', 'single-a'), ('guard-b', 'single-b'),
               ('guard-a', 'merged'), ('guard-b', 'merged')]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(newline='') as f:
        return [dict(row, source_csv_line=i+2) for i, row in enumerate(csv.DictReader(f))]


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def save_csv(path, rows):
    assert rows
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def constants(path):
    result = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in ('TESTS', 'VARIANTS'):
                    result[target.id] = ast.literal_eval(node.value)
    assert set(result) == {'TESTS', 'VARIANTS'}
    return result['TESTS'], result['VARIANTS']


def describe(values):
    assert values
    m = statistics.median(values)
    q = statistics.quantiles(values, n=4, method='inclusive')
    return {'n': len(values), 'median_percent': m, 'p25_percent': q[0], 'p75_percent': q[2],
            'minimum_percent': min(values), 'maximum_percent': max(values),
            'negative_count': sum(x < 0 for x in values),
            'zero_count': sum(x == 0 for x in values),
            'positive_count': sum(x > 0 for x in values),
            'median_direction': 'negative' if m < 0 else 'positive' if m > 0 else 'zero'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, default=EXPERIMENT)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    exp = args.experiment.resolve()
    out = args.out.resolve() if args.out else exp/'order-analysis'
    out.mkdir(parents=True, exist_ok=True)
    tests, variants = constants(exp/'run.py')
    assert len(tests) == 4 and len(variants) == 6
    initial_plan = json.loads((exp/'results/plan.json').read_text())
    confirm_plan = json.loads((exp/'confirmation/plan.json').read_text())
    assert sha(exp/'run.py') == initial_plan['script_sha256'] == confirm_plan['base_script_sha256']
    assert sha(exp/'confirm.py') == confirm_plan['script_sha256']
    files = ['run.py', 'confirm.py', 'results/plan.json', 'confirmation/plan.json',
             'results/timings.csv', 'confirmation/timings.csv', 'confirmation/noise.csv']
    sources = {name: sha(exp/name) for name in files}
    noise = read_csv(exp/'confirmation/noise.csv')
    assert len(noise) == 48
    assert initial_plan['tests'] == confirm_plan['tests'] == tests
    assert initial_plan['variants'] == confirm_plan['variants'] == variants
    all_pairs, order_groups, position_groups = [], [], []
    normalized, normalized_groups, position_all_variants = [], [], []
    balance, contexts, aa_contexts, aa_pairs, order_direction_counts = [], [], [], [], []

    for stage, folder in [('initial', 'results'), ('confirmation', 'confirmation')]:
        rows = read_csv(exp/folder/'timings.csv')
        assert len(rows) == 672
        for row in rows:
            for key in ('batch', 'round', 'position', 'repetitions', 'elapsed_ns'):
                row[key] = int(row[key])
            assert row['elapsed_ns'] > 0
        measured = [r for r in rows if r['phase'] == 'measure']
        assert len(measured) == 576
        keyed = {(r['batch'], r['round'], r['input'], r['variant']): r for r in measured}
        assert len(keyed) == 576
        for b in (1, 2):
            batch_rows = [r for r in rows if r['batch'] == b]
            expected = [('warmup', w, name, pos, v)
                        for w in range(2) for name in tests for pos, v in enumerate(variants)]
            for r in range(12):
                for name in tests[r % 4:] + tests[:r % 4]:
                    shift = (r + tests.index(name) + b - 1) % 6
                    order = variants[shift:] + variants[:shift]
                    if r >= 6:
                        order = order[::-1]
                    expected.extend(('measure', r, name, pos, v) for pos, v in enumerate(order))
            actual = [(r['phase'], r['round'], r['input'], r['position'], r['variant']) for r in batch_rows]
            assert actual == expected, (stage, b, 'saved sequence differs from frozen schedule')
            # Reconstruct only the immediately preceding scheduled experiment run.
            # Separate CSVs have no shared timestamps; insertion points come from confirm.py.
            previous = None
            for phase in ['warmup'] + list(range(12)):
                block = [r for r in batch_rows if (r['phase'] == 'warmup' if phase == 'warmup' else r['phase'] == 'measure' and r['round'] == phase)]
                for row in block:
                    if row['phase'] == 'measure':
                        contexts.append({'stage': stage, 'batch': b, 'round': row['round'],
                            'input': row['input'], 'variant': row['variant'], 'position': row['position'],
                            'previous_phase': previous['phase'] if previous else 'unknown',
                            'previous_input': previous['input'] if previous else 'unknown',
                            'previous_variant': previous['variant'] if previous else 'unknown',
                            'same_input_as_previous': bool(previous and previous['input'] == row['input']),
                            'same_variant_as_previous': bool(previous and previous['variant'] == row['variant']),
                            'source_csv_line': row['source_csv_line']})
                    previous = row
                if stage == 'confirmation' and phase in (3, 7, 11):
                    checkpoint = phase + 1
                    aa = [r for r in noise if int(r['batch']) == b and int(r['checkpoint']) == checkpoint]
                    assert [(r['input'], r['side']) for r in aa] == [(name, side) for name in tests for side in ('first', 'second')]
                    for row in aa:
                        assert row['variant'] == 'single-a'
                        aa_contexts.append({'batch': b, 'checkpoint': checkpoint, 'input': row['input'],
                            'side': row['side'], 'variant': row['variant'],
                            'previous_phase': previous['phase'], 'previous_input': previous['input'],
                            'previous_variant': previous['variant'], 'previous_side': previous.get('side', ''),
                            'same_input_as_previous': previous['input'] == row['input'],
                            'same_variant_as_previous': previous['variant'] == row['variant'],
                            'elapsed_ns': int(row['elapsed_ns']), 'source_csv_line': row['source_csv_line']})
                        previous = dict(row, phase='aa')
                    for name in tests:
                        first, second = [r for r in aa_contexts if r['batch'] == b and r['checkpoint'] == checkpoint and r['input'] == name]
                        aa_pairs.append({'batch': b, 'checkpoint': checkpoint, 'input': name,
                            'first_previous_input': first['previous_input'],
                            'first_previous_variant': first['previous_variant'],
                            'second_previous_input': second['previous_input'],
                            'second_previous_variant': second['previous_variant'],
                            'first_elapsed_ns': first['elapsed_ns'], 'second_elapsed_ns': second['elapsed_ns'],
                            'second_over_first_percent': 100*(second['elapsed_ns']/first['elapsed_ns']-1),
                            'first_csv_line': first['source_csv_line'], 'second_csv_line': second['source_csv_line']})

            for name in tests:
                for v in variants:
                    counts = Counter(r['position'] for r in measured if r['batch'] == b and r['input'] == name and r['variant'] == v)
                    assert counts == Counter({p: 2 for p in range(6)})
                    balance.append({'stage': stage, 'batch': b, 'input': name, 'variant': v,
                                    **{f'position_{p}_n': counts[p] for p in range(6)}})
                for guard, baseline in COMPARISONS:
                    pairs = []
                    for r in range(12):
                        g, c = keyed[b, r, name, guard], keyed[b, r, name, baseline]
                        item = {'stage': stage, 'batch': b, 'round': r, 'input': name,
                                'comparison': guard+'/'+baseline, 'guard': guard, 'baseline': baseline,
                                'guard_position': g['position'], 'baseline_position': c['position'],
                                'guard_order': 'before' if g['position'] < c['position'] else 'after',
                                'position_gap': g['position'] - c['position'],
                                'guard_elapsed_ns': g['elapsed_ns'], 'baseline_elapsed_ns': c['elapsed_ns'],
                                'change_percent': 100*(g['elapsed_ns']/c['elapsed_ns']-1),
                                'guard_csv_line': g['source_csv_line'], 'baseline_csv_line': c['source_csv_line']}
                        pairs.append(item)
                    all_pairs.extend(pairs)
                    prefix = {'stage': stage, 'batch': b, 'input': name, 'comparison': guard+'/'+baseline}
                    for order in ('before', 'after'):
                        values = [r['change_percent'] for r in pairs if r['guard_order'] == order]
                        assert len(values) == 6
                        order_groups.append(dict(prefix, guard_order=order, **describe(values)))
                    for pos in range(6):
                        selected = [r for r in pairs if r['guard_position'] == pos]
                        assert len(selected) == 2
                        position_groups.append(dict(prefix, guard_position=pos,
                            baseline_positions=';'.join(str(r['baseline_position']) for r in selected),
                            **describe([r['change_percent'] for r in selected])))
                for r in range(12):
                    middle = statistics.median(keyed[b, r, name, v]['elapsed_ns'] for v in variants)
                    for v in variants:
                        row = keyed[b, r, name, v]
                        normalized.append({'stage': stage, 'batch': b, 'round': r, 'input': name,
                            'variant': v, 'position': row['position'], 'elapsed_ns': row['elapsed_ns'],
                            'same_round_six_variant_median_ns': middle,
                            'normalized_percent': 100*(row['elapsed_ns']/middle-1),
                            'source_csv_line': row['source_csv_line']})
                for v in variants:
                    for pos in range(6):
                        values = [r['normalized_percent'] for r in normalized if r['stage'] == stage and r['batch'] == b and r['input'] == name and r['variant'] == v and r['position'] == pos]
                        assert len(values) == 2
                        normalized_groups.append({'stage': stage, 'batch': b, 'input': name,
                            'variant': v, 'position': pos, **describe(values)})
                for pos in range(6):
                    values = [r['normalized_percent'] for r in normalized if r['stage'] == stage and r['batch'] == b and r['input'] == name and r['position'] == pos]
                    assert len(values) == 12
                    position_all_variants.append({'stage': stage, 'batch': b, 'input': name,
                                                 'position': pos, **describe(values)})
        for guard, baseline in COMPARISONS:
            signs = []
            for b in (1, 2):
                for name in tests:
                    pair = [r for r in order_groups if r['stage'] == stage and r['batch'] == b and r['input'] == name and r['comparison'] == guard+'/'+baseline]
                    assert len(pair) == 2
                    signs.append([r['median_direction'] for r in pair])
            order_direction_counts.append({'stage': stage, 'comparison': guard+'/'+baseline,
                'input_batch_cells': 8,
                'opposite_order_median_sign_cells': sum(set(x) == {'negative', 'positive'} for x in signs),
                'both_negative_cells': sum(x == ['negative', 'negative'] for x in signs),
                'both_positive_cells': sum(x == ['positive', 'positive'] for x in signs),
                'contains_zero_median_cells': sum('zero' in x for x in signs)})

    aa_summary = []
    for name in tests:
        for b in ('1', '2', 'all'):
            selected = [r for r in aa_pairs if r['input'] == name and (b == 'all' or r['batch'] == int(b))]
            aa_summary.append({'input': name, 'batch': b,
                'first_previous_inputs': ';'.join(sorted({r['first_previous_input'] for r in selected})),
                'second_previous_inputs': ';'.join(sorted({r['second_previous_input'] for r in selected})),
                **describe([r['second_over_first_percent'] for r in selected])})
    for r in aa_contexts:
        if r['input'] == 'source-code':
            assert r['previous_input'] == ('access-log' if r['side'] == 'first' else 'source-code')
            assert r['previous_variant'] == 'single-a'
    source_main = [r for r in contexts if r['stage'] == 'confirmation' and r['input'] == 'source-code']
    assert all(r['same_input_as_previous'] == (r['position'] > 0) for r in source_main)
    assert all(not r['same_variant_as_previous'] for r in source_main if r['position'] > 0)
    text = (exp/'confirm.py').read_text().splitlines()
    first = next(i for i, line in enumerate(text) if 'if r+1 in (4, 8, 12):' in line)
    last = next(i for i in range(first+1, len(text)) if 'print(' in text[i])
    code_evidence = {'file': 'confirm.py', 'sha256': sources['confirm.py'],
        'line_start': first+1, 'line_end': last,
        'excerpt': '\n'.join(text[first:last]), 'input_order_literal_from_run_py': tests,
        'inference': 'Execution sequence reconstructed from the frozen runner and exact CSV order; CSVs do not contain common wall-clock timestamps. Previous means previous scheduled experiment run, not every OS process.'}
    outputs = {'paired-observations.csv': all_pairs, 'paired-by-order.csv': order_groups,
        'paired-by-guard-position.csv': position_groups,
        'normalized-observations.csv': normalized,
        'normalized-by-variant-position.csv': normalized_groups,
        'normalized-by-position-all-variants.csv': position_all_variants,
        'position-balance.csv': balance, 'main-predecessor-context.csv': contexts,
        'aa-predecessor-context.csv': aa_contexts, 'aa-pairs.csv': aa_pairs,
        'aa-summary.csv': aa_summary, 'order-direction-counts.csv': order_direction_counts}
    for name, values in outputs.items():
        save_csv(out/name, values)
    overview = ['# 全部先后分组结果', '',
        '负值表示 guard 耗时较少。每个先/后组均为六个同轮配对观察，仅作描述；没有新增显著性检验。', '',
        '| 阶段 | 输入 | 批次 | 比较 | guard 先运行，中位 % | n | guard 后运行，中位 % | n |',
        '| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |']
    matrices = ['# 全部变体的位置归一化描述', '',
        '单条值 = 100 × (该运行耗时 / 同输入、同批次、同轮六个变体耗时的中位数 − 1)。',
        '以下每个单元格是两个观察值的中位数（n=2）。它仍混合方案差异、时间变化与前序效应，不能解释为位置造成的性能变化。', '']
    for stage in ['initial', 'confirmation']:
        for name in tests:
            for b in (1, 2):
                for guard, baseline in COMPARISONS:
                    group = {r['guard_order']: r for r in order_groups if r['stage'] == stage and r['input'] == name and r['batch'] == b and r['comparison'] == guard+'/'+baseline}
                    a, z = group['before'], group['after']
                    overview.append(f'| {stage} | {name} | {b} | {guard}/{baseline} | {a["median_percent"]:+.4f} | {a["n"]} | {z["median_percent"]:+.4f} | {z["n"]} |')
                matrices += [f'## {stage} / {name} / batch {b}', '',
                    '| 变体 | 位置 0 | 位置 1 | 位置 2 | 位置 3 | 位置 4 | 位置 5 |',
                    '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
                for variant in variants:
                    group = {r['position']: r for r in normalized_groups if r['stage'] == stage and r['input'] == name and r['batch'] == b and r['variant'] == variant}
                    matrices.append('| '+variant+' | '+' | '.join(f'{group[pos]["median_percent"]:+.4f}' for pos in range(6))+' |')
                matrices.append('')
    (out/'paired-order-overview.md').write_text('\n'.join(overview)+'\n')
    (out/'position-matrices.md').write_text('\n'.join(matrices)+'\n')
    save_json(out/'analysis.json', {
        'mode': 'post-hoc descriptive analysis of already collected data; no new execution',
        'sources_sha256': sources, 'analysis_script_sha256': sha(Path(__file__)),
        'row_counts': {name: len(values) for name, values in outputs.items()},
        'code_evidence': code_evidence,
        'paired_by_order': order_groups, 'paired_by_guard_position': position_groups,
        'normalized_by_variant_position': normalized_groups,
        'normalized_by_position_all_variants': position_all_variants,
        'order_direction_counts': order_direction_counts, 'aa_summary': aa_summary,
        'source_code_main_predecessors': {'formal_runs': len(source_main),
            'position_0_different_input': sum(r['position'] == 0 and not r['same_input_as_previous'] for r in source_main),
            'positions_1_to_5_same_input_different_variant': sum(r['position'] > 0 and r['same_input_as_previous'] and not r['same_variant_as_previous'] for r in source_main)},
        'limits': ['Order subgroups n=6 and guard-position subgroups n=2 per input/batch/comparison; descriptive only.',
            'No new confidence intervals, significance screens, multiple-comparison claims, or adjusted performance numbers.',
            'Within-round normalization reduces common multiplicative drift but retains genuine variant differences, serial drift, input transitions, and predecessor effects; it is not a causal position estimate.',
            'A/A first source-code run follows access-log; second repeats source-code with the same binary. Main source-code positions 1..5 follow the same input with a different binary. A/A is not a uniform error or correction factor for the main comparison.',
            'Balanced marginal position counts do not eliminate interactions, temporal dependence, or order carryover.']})
    for name, digest in sources.items():
        assert sha(exp/name) == digest, ('source changed while analyzing', name)
    print(json.dumps({'source_hashes_verified': len(sources), 'output_rows': {name: len(values) for name, values in outputs.items()},
                      'executed_benchmarks': 0}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
