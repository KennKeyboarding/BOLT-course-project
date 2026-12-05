#!/usr/bin/env python3
"""Extract observed sampling hotspots and per-function guard decisions."""
import argparse
import hashlib
import csv
import json
import re
import subprocess
from pathlib import Path

HOT = ['deflate_slow', 'longest_match', 'inflate', 'inflate_fast',
       '_tr_flush_block', 'compress2', 'uncompress2', 'adler32_z',
       'compress_block', 'build_tree']
TESTS = ['access-log', 'source-code', 'telemetry', 'mixed-backup']


def counters(text):
    line = next((x for x in text.splitlines()
                 if 'fallthrough profile agreement (' in x), None)
    if line is None:
        return None
    return {k: int(v) for k, v in re.findall(r'([a-z-]+)=(\d+)', line)}


def flat(text):
    result = {}
    for line in text.split('Call graph', 1)[0].splitlines():
        fields = line.split()
        if len(fields) < 4:
            continue
        try:
            percent, cumulative, seconds = map(float, fields[:3])
        except ValueError:
            continue
        name = ' '.join(fields[6:] if len(fields) >= 7 else fields[3:])
        result[name] = {'self_percent': percent, 'self_seconds': seconds}
    return result


def layouts(text):
    result = {}
    for match in re.finditer(r'Binary Function "([^"]+)" after reorder-blocks \{(.*?)\n\}', text, re.S):
        data = match[2]
        get = lambda key: re.search(r'^\s*' + key + r'\s*:\s*(.*)$', data, re.M)
        layout, count, size = get('BB Layout'), get('BB Count'), get('Size')
        canonical = re.sub(r'(/\d+)?(\(\*\d+\))?$', '', match[1])
        result[canonical] = {'blocks': int(count[1]) if count else None,
                            'input_size': size[1] if size else None,
                            'candidate_order': layout[1] if layout else None}
    return result


def normalized_functions(text):
    result = {}
    matches = list(re.finditer(r'^([0-9a-f]+) <([^>]+)>:\n', text, re.M))
    for i, match in enumerate(matches):
        if match[2] not in HOT:
            continue
        end = matches[i+1].start() if i+1 < len(matches) else len(text)
        body = text[match.end():end]
        lines = []
        for line in body.splitlines():
            ins = re.match(r'^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(.*)$', line)
            if ins:
                asm = ins[1].split('//', 1)[0].strip()
                asm = re.sub(r'\b[0-9a-f]+ (<[^>]+>)', r'\1', asm)
                lines.append(' '.join(asm.split()))
        result[match[2]] = {'address': match[1], 'instructions': len(lines),
                           'normalized_assembly': lines,
                           'normalized_sha256': hashlib.sha256(('\n'.join(lines)+'\n').encode()).hexdigest()}
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('results', type=Path)
    parser.add_argument('--resolve-functions', action='store_true', help='Run extra diagnostic BOLT invocations with actual profile symbol names')
    args = parser.parse_args()
    out = args.results
    if args.resolve_functions:
        symbols = {parts[1] for line in (out/'train-a.fdata').read_text().splitlines() if len(parts := line.split()) >= 2}
        mapping = {name: sorted(s for s in symbols if s == name or s.startswith(name+'/')) for name in HOT}
        (out/'focus-symbols.json').write_text(json.dumps(mapping, indent=2)+'\n')
        bolt = json.loads((out/'environment.json').read_text())['tools']['modified']['path']
        common = ['--reorder-blocks=ext-tsp','--tsp-threshold=0','--reorder-functions=none','--split-functions=0','--no-threads','--verify-cfg','--print-reordered']
        for name, syms in mapping.items():
            for symbol in syms:
                assert len(syms) == 1, (name, syms)
                for a,b in [('a','b'),('b','a')]:
                    target = out/('focus-resolved-'+name+'-'+a)
                    with target.with_suffix('.log').open('w') as log:
                        subprocess.run([bolt,str(out/'zbench'),'-o',str(target),'--data='+str(out/('train-'+a+'.fdata')),*common,'--funcs='+symbol,'--reorder-blocks-profile-agreement','--reorder-blocks-agreement-profile='+str(out/('train-'+b+'.fdata'))],stdout=log,stderr=subprocess.STDOUT,check=True)
    sampled = {name: flat((out / ('gprof-' + name + '.txt')).read_text()) for name in TESTS}
    def decision(name, a):
        candidates=[out/('focus-resolved-'+name+'-'+a+'.log'),out/('focus-'+name+'-'+a+'.log')]
        found=next((p for p in candidates if p.exists()), None)
        return counters(found.read_text()) if found else None
    decisions = {name: {a: decision(name,a) for a in 'ab'} for name in HOT}
    candidate = {a: layouts((out / ('single-' + a + '.log')).read_text()) for a in 'ab'}
    whole_layout = {v: layouts((out/(v+'.log')).read_text()) for v in ['single-a','single-b','guard-a','guard-b','merged','none']}
    disassembly = {v: normalized_functions((out/(v+'.dis')).read_text()) for v in ['input','single-a','single-b','guard-a','guard-b','merged','none']}
    (out/'hotspot-disassembly.json').write_text(json.dumps(disassembly,indent=2)+'\n')
    equality = {name:{a+'/'+b: disassembly[a][name]['normalized_sha256']==disassembly[b][name]['normalized_sha256'] for a,b in [('guard-a','none'),('guard-b','none'),('guard-a','single-a'),('guard-b','single-b'),('guard-a','guard-b')]} for name in HOT if all(name in x for x in disassembly.values())}
    evidence = {'diagnostic_sampling': sampled,'whole_program_layouts':whole_layout,'whole_program_normalized_instruction_equality':equality, 'isolated_function_decisions': decisions,
                'single_profile_candidate_layouts': candidate,
                'all_function_counters': {a: counters((out / ('guard-' + a + '.log')).read_text()) for a in 'ab'},
                'interpretation': 'gprof percentages refer only to an independent -pg build. '
                  'They identify candidate hotspots, not time shares of measured binaries. '
                  'Focus runs isolate named functions; whole-program runs determine timed layouts. '
                  'Counters give the first rejection reason per function, not every candidate branch. '
                  'Whole-program normalized instruction comparisons remove encoded instruction bytes and absolute addresses next to symbolic targets, while retaining mnemonics and relative symbolic offsets. '
                  'Missing candidate entries mean print-reordered did not report a layout modification, '
                  'not proof of an absent function.'}
    (out / 'mechanism-evidence.json').write_text(json.dumps(evidence, indent=2) + '\n')
    with (out / 'hotspots.csv').open('w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['input', 'function', 'diagnostic_self_percent', 'diagnostic_self_seconds',
                    'primary_a_guard_counters', 'primary_b_guard_counters',
                    'primary_a_candidate_blocks', 'primary_b_candidate_blocks'])
        for test in TESTS:
            for name, sample in sorted(sampled[test].items(), key=lambda item: -item[1]['self_percent']):
                if name not in HOT and sample['self_percent'] < 2:
                    continue
                w.writerow([test, name, sample['self_percent'], sample['self_seconds'],
                            json.dumps(decisions.get(name, {}).get('a'), sort_keys=True),
                            json.dumps(decisions.get(name, {}).get('b'), sort_keys=True),
                            candidate['a'].get(name, {}).get('blocks'),
                            candidate['b'].get(name, {}).get('blocks')])
    print('Saved mechanism-evidence.json and hotspots.csv')


if __name__ == '__main__':
    main()
