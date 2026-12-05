#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'Usage: %s LLVM_BOLT NEW_RUN_DIRECTORY\n' "$0" >&2
    exit 2
fi
bolt=$(realpath -- "$1")
script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
mkdir -- "$2"
cd -- "$2"

"$bolt" --version > bolt-version.txt
grep -Fx 'BOLT revision 9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58' bolt-version.txt
clang -O2 -fno-pie -no-pie -Wl,--emit-relocs \
    "$script_dir/driver.c" "$script_dir/dispatch.S" -o input
objdump -d --disassemble=probe_dispatch input > input.dis
python3 "$script_dir/make_inputs.py"
"$bolt" input -o instrumented --instrument \
    --instrumentation-file="$PWD/training.fdata" \
    --instrumentation-binpath="$PWD/instrumented" > instrument.log 2>&1

layout_opts=(--funcs=probe_dispatch --split-functions=0 --reorder-functions=none
             --reorder-blocks=ext-tsp --print-reordered --no-threads)
emit_layout() {
    local output=$1
    local profile=$2
    shift 2
    "$bolt" input -o "$output" --data="$profile.fdata" "${layout_opts[@]}" "$@" \
        > "$output.log" 2>&1
    objdump -d --disassemble=probe_dispatch "$output" > "$output.dis"
}

for proportion in 51-49 49-51 95-5; do
    name="train-$proportion"
    ./instrumented "$name.bin" 1 > "$name.out"
    mv -- training.fdata "$name.fdata"
    emit_layout "layout-$proportion" "$name" --tsp-threshold=0
    emit_layout "default-$proportion" "$name"
done

python3 - <<'PY'
import json
from pathlib import Path

for name, expected in json.loads(Path("inputs.json").read_text()).items():
    if not name.startswith("train-"):
        continue
    profile = Path(f"{name}.fdata").read_text().splitlines()
    edges = {}
    for line in profile:
        fields = line.split()
        if (len(fields) == 8 and fields[1:3] == ["probe_dispatch", "0"]
                and fields[4] == "probe_dispatch"):
            destination, count = fields[5], int(fields[7])
            edges[destination] = edges.get(destination, 0) + count
    if edges != {"4": expected["one_count"], "c": expected["zero_count"]}:
        raise SystemExit(f"Unexpected edge counts in {name}: {edges}")
    if Path(f"{name}.out").read_text() != f"sum={expected['sum_once']}\n":
        raise SystemExit(f"Unexpected instrumented checksum in {name}")
    print(f"{name} has measured edge counts {edges}")
PY

sha256sum input train-*.fdata layout-51-49 layout-49-51 > build-checksums.sha256
