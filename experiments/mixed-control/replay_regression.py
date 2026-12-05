#!/usr/bin/env python3
"""Replay the two AArch64 lit files with fixed BOLT and available LLVM test tools.

This is an auxiliary check, not a substitute for running the same files via lit
in the clean LLVM build. It also executes generated ELF files on native AArch64.
"""
import argparse
import hashlib
import json
import platform
import re
import shlex
import subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--source', type=Path, required=True, help='LLVM monorepo root')
    p.add_argument('--bolt', type=Path, required=True)
    p.add_argument('--tools', type=Path, default=Path('/usr/lib/llvm-18/bin'))
    p.add_argument('--clang', default='clang')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    assert platform.system() == 'Linux' and platform.machine() in ('aarch64', 'arm64')
    a.source, a.bolt, a.tools, a.out = (v.resolve() for v in (a.source, a.bolt, a.tools, a.out))
    a.out.mkdir(parents=True, exist_ok=True)
    assert not any(a.out.iterdir()), 'Use an empty directory to preserve prior logs'
    q = shlex.quote
    versions = {'llvm-bolt': subprocess.check_output([a.bolt, '--version'], text=True)}
    for tool in ('llvm-mc', 'llvm-objdump', 'llvm-strip', 'FileCheck'):
        versions[tool] = subprocess.check_output([a.tools / tool, '--version'], text=True)
    (a.out / 'tool-versions.json').write_text(json.dumps(versions, indent=2) + '\n')
    assert '9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58' in versions['llvm-bolt']
    results = []
    for base in ('reorder-blocks-profile-agreement', 'reorder-blocks-profile-agreement-multiple'):
        src = a.source / 'bolt/test/AArch64' / (base + '.s')
        directory = a.out / base
        directory.mkdir()
        prefix = directory / 'test'
        replacements = {
            '%clang': q(a.clang),
            '%cflags': '--target=aarch64-unknown-linux-gnu -nostartfiles -nostdlib -ffreestanding -Wl,-z,defs',
            '%s': q(str(src)), '%t': q(str(prefix)),
            'link_fdata': 'python3 ' + q(str(a.source / 'bolt/test/link_fdata.py')),
            'llvm-bolt': q(str(a.bolt)),
        }
        replacements.update({name: q(str(a.tools / name)) for name in ('llvm-mc', 'llvm-objdump', 'llvm-strip', 'FileCheck')})
        commands, pending = [], ''
        for line in src.read_text().splitlines():
            match = re.match(r'# RUN: (.*)', line)
            if not match:
                continue
            part = match.group(1).rstrip()
            pending += part[:-1] + ' ' if part.endswith('\\') else part
            if not part.endswith('\\'):
                command = pending
                for old, new in replacements.items():
                    command = command.replace(old, new)
                commands.append(command)
                pending = ''
        assert not pending
        (directory / 'commands.sh').write_text('set -euo pipefail\n' + '\n'.join(commands) + '\n')
        for number, command in enumerate(commands, 1):
            with (directory / f'command-{number:02d}.log').open('w') as log:
                completed = subprocess.run(['bash', '-o', 'pipefail', '-c', command], stdout=log, stderr=subprocess.STDOUT)
            assert completed.returncode == 0, f'{base}: RUN {number} failed: {command}'
        # The three-block fixture returns 11 as process status; the multi-branch
        # fixture exits 0 only after checking both loop outcomes and mixed_choice.
        variants = ('exe', 'off', 'on', 'agreed') if base.endswith('multiple') else (
            'exe', 'off', 'conflict', 'agreed', 'single', 'tied', 'incomplete',
            'absent-edge', 'zero-edge', 'both-zero-edges', 'unchanged')
        expected = 0 if base.endswith('multiple') else 11
        execution = []
        for suffix in variants:
            binary = Path(str(prefix) + '.' + suffix)
            result = subprocess.run([binary], capture_output=True)
            assert result.returncode == expected, (base, suffix, result.returncode)
            execution.append({'variant': suffix, 'exit_status': result.returncode})
        result = {'test': base, 'source_sha256': hashlib.sha256(src.read_bytes()).hexdigest(),
                  'run_directives_passed': len(commands), 'native_executions': execution}
        (directory / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        results.append(result)
    (a.out / 'summary.json').write_text(json.dumps(results, indent=2) + '\n')
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
