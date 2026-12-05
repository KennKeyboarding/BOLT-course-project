#!/usr/bin/env python3
import argparse
import csv
import hashlib
import json
import os
import platform
import random
import re
import struct
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median, quantiles


REVISION = "9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58"
OPTION = "--reorder-blocks-profile-agreement"
ADDITIONAL = "--reorder-blocks-agreement-profile"
MASK32 = (1 << 32) - 1
MASK64 = (1 << 64) - 1

# Ratios are percentages of class zero. The two training batches and each
# held-out input use separate seeds. Zero is the original taken successor.
CASES = {
    "probe": ("probe_dispatch", (51, 49), {"check": 50}),
    "disagreement": ("record_mix", (52, 49), {"zero-heavy": 53, "one-heavy": 47}),
    "agreement": ("record_mix", (95, 90), {"zero-heavy": 93}),
    "tie": ("record_mix", (52, 50), {"one-heavy": 48}),
    "no-swap": ("record_mix", (5, 10), {"one-heavy": 7}),
}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def ror32(x, shift):
    return ((x >> shift) | (x << (32 - shift))) & MASK32


def write_input(path, size, zero_percent, seed, is_probe):
    rng = random.Random(seed)
    zeros = size * zero_percent // 100
    kinds = [0] * zeros + [1] * (size - zeros)
    rng.shuffle(kinds)
    total = 0
    with path.open("wb") as data:
        for kind in kinds:
            payload = rng.getrandbits(32)
            data.write(struct.pack("<II", kind, payload))
            if is_probe:
                total += 3 if kind else 11
            elif kind:
                total += (((payload * 257) ^ ror32(payload, 13)) + (payload >> 3)) & MASK32
            else:
                total += (((payload * 65521) ^ ror32(payload, 7)) + (payload << 1)) & MASK32
    return {"records": size, "zeros": zeros, "ones": size - zeros,
            "seed": seed, "sum_once": total, "sha256": sha256(path)}


def command(args, log=None):
    if log is None:
        return subprocess.check_output(args, text=True)
    with log.open("w") as output:
        subprocess.run(args, stdout=output, stderr=subprocess.STDOUT, check=True)
    return log.read_text()


def run_workload(binary, data, repetitions, expected):
    start = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    output = subprocess.check_output([binary, data, str(repetitions)], timeout=90)
    elapsed = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - start
    if output != f"sum={expected}\n".encode():
        raise RuntimeError(f"{binary.name} on {data.name}: expected {expected}, got {output!r}")
    return elapsed


def disassemble(path, symbol, output_path=None):
    output = command(["objdump", "-d", f"--disassemble={symbol}", path])
    (output_path or path.with_suffix(".dis")).write_text(output)
    branch = re.search(r"\b(cbz|cbnz)\s+w0,", output)
    if not branch:
        raise RuntimeError(f"Could not identify the entry branch in {path}")
    return "zero" if branch[1] == "cbnz" else "one"


def text_dump(path):
    return command(["objdump", "-s", "-j", ".text", path]).split("Contents of section .text:\n", 1)[1]


def check_profile(path, symbol, dataset):
    counts = {}
    for line in path.read_text().splitlines():
        f = line.split()
        if (len(f) == 8 and f[1:3] == [symbol, "0"] and f[4] == symbol):
            to = int(f[5], 16)
            counts[to] = counts.get(to, 0) + int(f[7])
    zero_offset = 12 if symbol == "probe_dispatch" else 24
    if counts != {4: dataset["ones"], zero_offset: dataset["zeros"]}:
        raise RuntimeError(f"Unexpected measured branch counts in {path}: {counts}")
    return {"to_zero": counts[zero_offset], "to_one": counts[4], "sha256": sha256(path)}


def prepare_case(args, case, index, work, checks):
    symbol, ratios, held_out = CASES[case]
    folder = work / case
    folder.mkdir()
    binary = args.bins / ("probe" if case == "probe" else "record-mix")
    if disassemble(binary, symbol, folder / "input.dis") != "one":
        raise RuntimeError(f"Unexpected original fallthrough for {symbol}")
    seed = 2026111900 + 100 * index
    data = {}
    for i, (name, ratio) in enumerate(zip(("train-a", "train-b"), ratios)):
        data[name] = write_input(folder / f"{name}.bin", 20_000, ratio, seed + i, case == "probe")
    for i, (name, ratio) in enumerate(held_out.items()):
        data[name] = write_input(folder / f"{name}.bin", 80_000, ratio, seed + 10 + i, case == "probe")

    instrumented = folder / "instrumented"
    dump = folder / "training.fdata"
    command([args.bolt, binary, "-o", instrumented, "--instrument",
             f"--instrumentation-file={dump}", f"--instrumentation-binpath={instrumented}"],
            folder / "instrument.log")
    measured = {}
    for train in ("train-a", "train-b"):
        checksum = data[train]["sum_once"]
        run_workload(instrumented, folder / f"{train}.bin", 1, checksum)
        checks.writerow([case, train, "instrumented", 1, checksum])
        profile = folder / f"{train}.fdata"
        dump.rename(profile)
        measured[train] = check_profile(profile, symbol, data[train])

    common = [f"--funcs={symbol}", "--reorder-blocks=ext-tsp", "--tsp-threshold=0",
              "--reorder-functions=none", "--split-functions=0", "--no-threads",
              "--print-reordered", "--verify-cfg"]
    layout = {}
    suffixes = ("a", "b")
    for direction, other in (suffixes, suffixes[::-1]):
        primary = folder / f"train-{direction}.fdata"
        supplement = folder / f"train-{other}.fdata"
        paths = {mode: folder / f"{direction}-{mode}" for mode in ("upstream", "off", "on")}
        for mode, path in paths.items():
            bolt = args.upstream if mode == "upstream" else args.bolt
            extra = [] if mode == "upstream" else [f"{ADDITIONAL}={supplement}",
                                                     f"{OPTION}={int(mode == 'on')}"]
            log = command([bolt, binary, "-o", path, f"--data={primary}", *common, *extra],
                          path.with_suffix(".log"))
            layout[path.name] = {"fallthrough": disassemble(path, symbol),
                                 "binary_sha256": sha256(path),
                                 "agreement": next((line for line in log.splitlines()
                                                    if "fallthrough profile agreement" in line), None)}

        if text_dump(paths["upstream"]) != text_dump(paths["off"]):
            raise RuntimeError(f"Upstream and option-off .text differ for {case}/{direction}")
        layout[f"{direction}-on"]["text_matches_off"] = text_dump(paths["off"]) == text_dump(paths["on"])

    # Exercise the single-profile fallback separately from the comparison.
    if case == "probe":
        path = folder / "single"
        log = command([args.bolt, binary, "-o", path, f"--data={folder / 'train-a.fdata'}",
                       *common, f"{OPTION}=1"], path.with_suffix(".log"))
        if "requires two distinct profiles" not in log or text_dump(path) != text_dump(folder / "a-off"):
            raise RuntimeError("Single-profile run did not reproduce the option-off layout")
        disassemble(path, symbol)

    for name in held_out:
        checksum = (3 * data[name]["sum_once"]) & MASK64
        for variant in (binary, *(folder / path for path in layout)):
            run_workload(variant, folder / f"{name}.bin", 3, checksum)
            checks.writerow([case, name, variant.name, 3, checksum])

    expected_off = "one" if case == "no-swap" else "zero"
    expected_on = "zero" if case == "agreement" else "one"
    if (layout["a-off"]["fallthrough"], layout["a-on"]["fallthrough"]) != (
            expected_off, expected_on):
        raise RuntimeError(f"Unexpected primary layout for {case}: {layout}")
    if case in ("probe", "disagreement") and (
            layout["b-off"]["fallthrough"], layout["b-on"]["fallthrough"]) != ("one", "one"):
        raise RuntimeError(f"Unexpected alternate layout for {case}: {layout}")
    expected_stat = {"agreement": "accepted=1", "no-swap": "skipped-no-swap=1"}.get(
        case, "preserved-disagreement=1")
    if expected_stat not in (layout["a-on"]["agreement"] or ""):
        raise RuntimeError(f"Expected {expected_stat} for {case}")
    if case in ("agreement", "no-swap") and not all(
            layout[f"{i}-on"]["text_matches_off"] for i in suffixes):
        raise RuntimeError("The controls must emit identical code with the option enabled")

    print(f"{case}: {layout['a-off']['fallthrough']} -> {layout['a-on']['fallthrough']} "
          f"({expected_stat})", flush=True)
    return {"symbol": symbol, "input_elf_sha256": sha256(binary), "datasets": data,
            "branch_profiles": measured, "layouts": layout}


def describe(values):
    q1, _, q3 = quantiles(values, n=4, method="inclusive")
    return {"median": median(values), "p25": q1, "p75": q3}


def summarize(batches, repeats):
    deltas = [[100 * (p["on"] / p["off"] - 1) for p in batch] for batch in batches]
    rng = random.Random(20261121)
    bootstraps = [median([v for batch in deltas for v in rng.choices(batch, k=len(batch))])
                  for _ in range(10_000)]
    cuts = quantiles(bootstraps, n=40, method="inclusive")
    times = {mode: describe([pair[mode] / 1e6 for batch in batches for pair in batch])
             for mode in ("off", "on")}
    return {"ms": times, "change_of_medians_percent": 100 * (times["on"]["median"] /
                                                           times["off"]["median"] - 1),
            "paired_percent": describe([v for batch in deltas for v in batch]),
            "paired_bootstrap_95_percent": [cuts[0], cuts[-1]],
            "paired_batch_medians_percent": [median(batch) for batch in deltas],
            "same_binary_median_absolute_percent": median(map(abs, repeats))}


def benchmark(args, evidence):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    # Interleave independent test inputs as well as the two binary variants.
    datasets = [(case, name) for case, (_, _, tests) in CASES.items() if case != "probe" for name in tests]
    measurements = {k: [[], []] for k in datasets}
    repeats = {k: [] for k in datasets}
    report_tz = timezone(timedelta(hours=8))
    started = datetime.now(report_tz).isoformat(timespec="seconds")
    with (args.out / "timings.csv").open("w", newline="") as log:
        writer = csv.writer(log, lineterminator="\n")
        writer.writerow(["phase", "batch", "pair", "case", "test_input", "position", "mode",
                         "repetitions", "elapsed_ns", "checksum"])

        def run_pair(phase, batch, pair, key, modes):
            case, name = key
            directory = args.out / case
            data = directory / f"{name}.bin"
            checksum = (evidence[case]["datasets"][name]["sum_once"] * args.repetitions) & MASK64
            samples = []
            for position, mode in enumerate(modes, 1):
                ns = run_workload(directory / f"a-{mode}", data, args.repetitions, checksum)
                samples.append(ns)
                writer.writerow([phase, batch + 1, pair, case, name, position,
                                 mode, args.repetitions, ns, checksum])
            log.flush()
            return samples

        for batch in range(2):
            for warmup in range(1, 4):
                for key in datasets:
                    run_pair("warmup", batch, warmup, key, ("off", "on"))
            for pair in range(1, args.pairs // 2 + 1):
                order = datasets if pair % 2 else datasets[::-1]
                for key in order:
                    modes = ("off", "on") if (pair + datasets.index(key)) % 2 else ("on", "off")
                    ns = run_pair("alternating", batch, pair, key, modes)
                    measurements[key][batch].append(dict(zip(modes, ns)))
                    if pair % 4 == 0:
                        first, second = run_pair("same-binary", batch, pair, key, ("off", "off"))
                        repeats[key].append(100 * (second / first - 1))
            print(f"Timing batch {batch + 1} complete", flush=True)

    for case, name in datasets:
        directory = args.out / case
        for mode in ("off", "on"):
            variant = f"a-{mode}"
            if sha256(directory / variant) != evidence[case]["layouts"][variant]["binary_sha256"]:
                raise RuntimeError(f"Timed ELF changed: {case}/{variant}")
        if sha256(directory / f"{name}.bin") != evidence[case]["datasets"][name]["sha256"]:
            raise RuntimeError(f"Timed input changed: {case}/{name}")

    summary = {f"{case}/{name}": summarize(measurements[case, name], repeats[case, name])
               for case, name in datasets}
    write_json(args.out / "summary.json", {
        "started_beijing_time": started,
        "finished_beijing_time": datetime.now(report_tz).isoformat(timespec="seconds"),
        "platform": platform.platform(), "cpu": cpu, "clock": "CLOCK_MONOTONIC_RAW",
        "pairs_per_input": args.pairs, "repetitions": args.repetitions, "results": summary,
    })


def main():
    parser = argparse.ArgumentParser(description="Verify and measure BOLT fallthrough agreement")
    parser.add_argument("action", choices=("verify", "bench"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--bolt", type=Path, default=Path("/opt/bolt/modified/bin/llvm-bolt"))
    parser.add_argument("--upstream", type=Path, default=Path("/opt/bolt/upstream/bin/llvm-bolt"))
    parser.add_argument("--bins", type=Path, default=Path("/opt/course/bin"))
    parser.add_argument("--pairs", type=int, default=32, help="alternating pairs per held-out input")
    parser.add_argument("--repetitions", type=int, default=1000, help="input traversals per timed launch")
    args = parser.parse_args()
    if args.pairs < 8 or args.pairs % 8 or args.repetitions < 1:
        parser.error("--pairs must be a positive multiple of eight and --repetitions must be positive")
    args.out.mkdir(exist_ok=True, parents=True)
    if any(args.out.iterdir()):
        parser.error("--out must name an empty directory")
    for label, bolt in (("modified", args.bolt), ("upstream", args.upstream)):
        version = command([bolt, "--version"])
        if f"BOLT revision {REVISION}" not in version:
            raise RuntimeError(f"{label} BOLT has the wrong revision")
        (args.out / f"{label}-version.txt").write_text(version)

    with (args.out / "checks.csv").open("w", newline="") as log:
        checks = csv.writer(log, lineterminator="\n")
        checks.writerow(["case", "input", "binary", "repetitions", "checksum"])
        evidence = {case: prepare_case(args, case, i, args.out, checks) for i, case in enumerate(CASES)}
    write_json(args.out / "layouts.json", evidence)
    if args.action == "bench":
        benchmark(args, evidence)
    print(f"Verified outputs and wrote results to {args.out}", flush=True)


if __name__ == "__main__":
    main()
