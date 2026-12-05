#!/usr/bin/env python3
"""Prepare a controlled multi-branch case, without collecting performance data."""
import argparse
import csv
import hashlib
import json
import random
import re
import struct
import subprocess
from pathlib import Path

REVISION = '9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58'
MASK = (1 << 32) - 1
HERE = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(args, log):
    args = list(map(str, args))
    with log.open('w') as output:
        subprocess.run(args, stdout=output, stderr=subprocess.STDOUT, check=True)
    return log.read_text()


def reference(first, second, payload):
    x = payload * (257 if first else 65521) & MASK
    shift = 13 if first else 7
    x ^= ((x >> shift) | (x << (32 - shift))) & MASK
    if second:
        return ((x + (x >> 3)) & MASK) ^ 0x55555555
    return ((x + (x << 1)) & MASK) ^ 0xaaaaaaaa


def dataset(path, n, first_percent, second_percent, seed):
    rng = random.Random(seed)
    a = [0] * (n * first_percent // 100) + [1] * (n - n * first_percent // 100)
    b = [0] * (n * second_percent // 100) + [1] * (n - n * second_percent // 100)
    rng.shuffle(a)
    rng.shuffle(b)
    total = 0
    with path.open('wb') as output:
        for first, second in zip(a, b):
            value = rng.getrandbits(32)
            output.write(struct.pack('<III', first, second, value))
            total += reference(first, second, value)
    return {'records': n, 'first_zero': a.count(0), 'second_zero': b.count(0),
            'seed': seed, 'sum_once': total, 'sha256': sha(path)}


def branches(binary, out):
    text = command(['objdump', '-d', '--disassemble=mixed_record', binary], out)
    return parse_branches(text)


def parse_branches(text):
    instructions = re.findall(r'^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(.*)$', text, re.M)
    matches = {}
    for index, instruction in enumerate(instructions):
        match = re.match(r'(cbz|cbnz)\s+w([01]),', instruction)
        if not match:
            continue
        mnemonic, register = match.groups()
        following = instructions[index + 1]
        if register == '0':
            expected = r'mov\s+w3,\s*#0xfff1' if mnemonic == 'cbnz' else r'mov\s+w3,\s*#0x101'
        else:
            expected = r'add\s+w0,\s*w2,\s*w2,\s*lsl #1' if mnemonic == 'cbnz' else r'add\s+w0,\s*w2,\s*w2,\s*lsr #3'
        assert re.match(expected, following), (instruction, following)
        matches[register] = mnemonic
    if set(matches) != {'0', '1'}:
        raise RuntimeError('Both source branches must remain visible')
    return {'first': 'zero' if matches['0'] == 'cbnz' else 'one',
            'second': 'zero' if matches['1'] == 'cbnz' else 'one'}


def counts(path):
    edges = {}
    for line in path.read_text().splitlines():
        f = line.split()
        if len(f) == 8 and f[0] == f[3] == '1' and f[1] == f[4] == 'mixed_record':
            key = (int(f[2], 16), int(f[5], 16))
            edges[key] = edges.get(key, 0) + int(f[7])
    return edges


def code_facts(path):
    instructions = re.findall(r'^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(.*)$', path.read_text(), re.M)
    patterns = [
        (r'(?:cbz|cbnz)\s+w0,', 'first-branch'),
        (r'mov\s+w3,\s*#0x101\b', 'first-one'),
        (r'mov\s+w3,\s*#0xfff1\b', 'first-zero'),
        (r'(?:cbz|cbnz)\s+w1,', 'second-branch'),
        (r'add\s+w0,\s*w2,\s*w2,\s*lsr #3', 'second-one'),
        (r'add\s+w0,\s*w2,\s*w2,\s*lsl #1', 'second-zero'),
    ]
    order = [label for instruction in instructions for pattern, label in patterns
             if re.match(pattern, instruction)]
    assert sorted(order) == sorted(label for _, label in patterns), order
    return {'semantic_block_order': order, 'instructions': instructions,
            'unconditional_branch_count': sum(bool(re.match(r'b\s', instruction)) for instruction in instructions),
            'instruction_count': len(instructions)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--bolt', type=Path, required=True)
    p.add_argument('--upstream', type=Path, required=True)
    p.add_argument('--merge-fdata', type=Path)
    p.add_argument('--cc', default='clang')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    a.out = a.out.resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    assert not any(a.out.iterdir()), 'Use an empty output directory'
    for name, binary in [('modified', a.bolt), ('upstream', a.upstream)]:
        text = command([binary, '--version'], a.out / (name + '-version.txt'))
        assert 'BOLT revision ' + REVISION in text
    binary = a.out / 'input'
    command([a.cc, '--version'], a.out / 'compiler-version.txt')
    command(['uname', '-a'], a.out / 'system.txt')
    command(['lscpu'], a.out / 'cpu.txt')
    command([a.cc, '-O2', '-fno-pie', '-no-pie', '-Wl,--emit-relocs',
             HERE / 'driver.c', HERE / 'kernel.S', '-o', binary], a.out / 'compile.log')
    info = {'input_elf_sha256': sha(binary), 'original': branches(binary, a.out / 'input.dis')}
    info['source_files_sha256'] = {name: sha(HERE / name) for name in ('driver.c', 'kernel.S', 'prepare.py', 'PLAN.md')}
    assert info['original'] == {'first': 'one', 'second': 'one'}
    data = {}
    for name, n, first, second, seed in [
            ('train-a', 20000, 60, 95, 2026120401),
            ('train-b', 20000, 40, 90, 2026120402),
            ('test-original-first', 80000, 45, 93, 2026120411),
            ('test-alternate-first', 80000, 80, 93, 2026120412),
            ('test-second-reversed', 80000, 45, 15, 2026120413)]:
        data[name] = dataset(a.out / (name + '.bin'), n, first, second, seed)
    info['datasets'] = data
    instrumented = a.out / 'instrumented'
    profile = a.out / 'training.fdata'
    command([a.bolt, binary, '--instrument', '-o', instrumented,
             '--instrumentation-file=' + str(profile),
             '--instrumentation-binpath=' + str(instrumented)], a.out / 'instrument.log')
    checks = []
    for name in ('train-a', 'train-b'):
        output = subprocess.check_output([instrumented, a.out / (name + '.bin'), '1'], text=True)
        assert output == f"sum={data[name]['sum_once']}\n"
        checks.append([name, 'instrumented', 1, data[name]['sum_once']])
        dest = a.out / (name + '.fdata')
        profile.rename(dest)
        edges = counts(dest)
        assert edges[0, 20] == data[name]['first_zero'], edges
        assert edges[0, 4] == data[name]['records'] - data[name]['first_zero'], edges
        assert edges[32, 48] == data[name]['second_zero'], edges
        assert edges[32, 36] == data[name]['records'] - data[name]['second_zero'], edges
    info['profiles'] = {name: {'sha256': sha(a.out / (name + '.fdata')),
                              'edges': {f'{x:x}->{y:x}': n for (x, y), n in counts(a.out / (name + '.fdata')).items()}}
                        for name in ('train-a', 'train-b')}
    common = ['--funcs=mixed_record', '--tsp-threshold=0', '--reorder-functions=none',
              '--split-functions=0', '--no-threads', '--print-reordered', '--verify-cfg']
    layout = {}
    for direction, other in [('a', 'b'), ('b', 'a')]:
        for mode in ('upstream', 'off', 'on'):
            name = direction + '-' + mode
            bolt = a.upstream if mode == 'upstream' else a.bolt
            extra = [] if mode == 'upstream' else [
                '--reorder-blocks-agreement-profile=' + str(a.out / ('train-' + other + '.fdata')),
                '--reorder-blocks-profile-agreement=' + str(int(mode == 'on'))]
            output = command([bolt, binary, '-o', a.out / name,
                              '--data=' + str(a.out / ('train-' + direction + '.fdata')),
                              '--reorder-blocks=ext-tsp', *common, *extra], a.out / (name + '.log'))
            layout[name] = {'fallthrough': branches(a.out / name, a.out / (name + '.dis')),
                            'sha256': sha(a.out / name),
                            'statistic': next((s for s in output.splitlines() if 'fallthrough profile agreement' in s), None)}
        text = lambda path: subprocess.check_output(['objdump', '-s', '-j', '.text', path], text=True).split('Contents of section .text:\n', 1)[1]
        assert text(a.out / (direction + '-upstream')) == text(a.out / (direction + '-off'))
    for direction in ('a', 'b'):
        name = 'none-' + direction
        command([a.bolt, binary, '-o', a.out / name, '--data=' + str(a.out / ('train-' + direction + '.fdata')),
                 '--reorder-blocks=none', *common], a.out / (name + '.log'))
        layout[name] = {'fallthrough': branches(a.out / name, a.out / (name + '.dis')), 'sha256': sha(a.out / name)}
    assert text(a.out / 'none-a') == text(a.out / 'none-b')
    info['upstream_off_text_equal'] = {'a': True, 'b': True}
    info['none_a_b_text_equal'] = True
    if a.merge_fdata:
        with (a.out / 'merged.fdata').open('w') as file:
            subprocess.run([a.merge_fdata, a.out / 'train-a.fdata', a.out / 'train-b.fdata'], stdout=file, check=True)
        command([a.upstream, binary, '-o', a.out / 'merged', '--data=' + str(a.out / 'merged.fdata'),
                 '--reorder-blocks=ext-tsp', *common], a.out / 'merged.log')
        layout['merged'] = {'fallthrough': branches(a.out / 'merged', a.out / 'merged.dis'), 'sha256': sha(a.out / 'merged')}
    for name in data:
        if name.startswith('train-'):
            continue
        expected = 3 * data[name]['sum_once'] % (1 << 64)
        for variant in ['input', *layout]:
            output = subprocess.check_output([a.out / variant, a.out / (name + '.bin'), '3'], text=True)
            assert output == f'sum={expected}\n', (name, variant, output)
            checks.append([name, variant, 3, expected])
    assert layout['a-off']['fallthrough'] == {'first': 'zero', 'second': 'zero'}, layout
    assert layout['a-on']['fallthrough'] == {'first': 'one', 'second': 'one'}, layout
    assert layout['b-off']['fallthrough'] == {'first': 'one', 'second': 'zero'}, layout
    assert layout['b-on']['fallthrough'] == {'first': 'one', 'second': 'zero'}, layout
    assert 'preserved-disagreement=1' in layout['a-on']['statistic']
    assert 'accepted=1' in layout['b-on']['statistic']
    info['original_code'] = code_facts(a.out / 'input.dis')
    for name in layout:
        layout[name]['code'] = code_facts(a.out / (name + '.dis'))
        text_dump = a.out / (name + '.text.txt')
        text_dump.write_text(text(a.out / name))
        layout[name]['text_dump_sha256'] = sha(text_dump)
    info['a_on_none_text_equal'] = text(a.out / 'a-on') == text(a.out / 'none-a')
    info['b_on_off_text_equal'] = text(a.out / 'b-on') == text(a.out / 'b-off')
    info['layouts'] = layout
    (a.out / 'mechanism.json').write_text(json.dumps(info, indent=2) + '\n')
    with (a.out / 'checks.csv').open('w') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['input', 'variant', 'repetitions', 'checksum'])
        writer.writerows(checks)
    print(json.dumps({name: value['fallthrough'] for name, value in layout.items()}, indent=2))
    print(f'{len(checks)} output checks passed; no performance measurements made')

if __name__ == '__main__':
    main()
