#!/usr/bin/env python3
"""Independently verify the complete saved real-zlib evidence, without execution.

No LLVM, zlib binary, container, or experiment runner is executed. All files in
the preparation manifest are required. The optional recorded branch case is
checked when present, with an explicit notice otherwise. Confidence intervals
are recomputed from recorded paired observations and the fixed bootstrap seed.
"""
import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import struct


ROOT = Path(__file__).resolve().parents[1]
TESTS = ("access-log", "source-code", "telemetry", "mixed-backup")
INPUTS = ("train-a", "train-b", *TESTS)
VARIANTS = ("single-a", "single-b", "merged", "guard-a", "guard-b", "none")
ALL_VARIANTS = (*VARIANTS, "upstream-a", "upstream-b", "none-b")
BASELINES = ("single-a", "single-b", "merged", "none")
REVISION = "9f73ca30c16e43c7b93552bb2c31ca7ef5f3ec58"
SOURCE_SHA = "9a93b2b7dfdac77ceba5a558a580e74667dd6fede4585b91eefb60f03b72df23"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_text())


def read_csv(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_output(meta, repeats):
    checksum = meta["hash"] * repeats % (1 << 64)
    return (f"input={meta['size']} compressed={meta['compressed']} "
            f"rounds={repeats} hash_sum={checksum}")


def elf_text(path):
    """Read the .text bytes and load address directly; no host objdump needed."""
    blob = path.read_bytes()
    require(blob[:6] == b"\x7fELF\x02\x01", f"not ELF64 little-endian: {path}")
    header = struct.unpack_from("<16sHHIQQQIHHHHHH", blob)
    require(header[2] == 183, f"not AArch64: {path}")
    offset, stride, count, names_index = header[6], header[11], header[12], header[13]
    require(stride >= 64 and 0 < names_index < count, f"bad ELF sections: {path}")
    sections = [struct.unpack_from("<IIQQQQIIQQ", blob, offset + i * stride)
                for i in range(count)]
    names = sections[names_index]
    strings = blob[names[4]:names[4] + names[5]]
    for section in sections:
        name = strings[section[0]:].split(b"\0", 1)[0]
        if name == b".text":
            require(section[4] + section[5] <= len(blob), f"truncated .text: {path}")
            return section[3], blob[section[4]:section[4] + section[5]]
    raise ValueError(f"no .text: {path}")


def quantile(values, p):
    values = sorted(values)
    x = (len(values) - 1) * p
    low, high = math.floor(x), math.ceil(x)
    return values[low] * (high - x) + values[high] * (x - low) if low != high else values[low]


def stats(values):
    return {"median": statistics.median(values),
            "p25": quantile(values, .25), "p75": quantile(values, .75)}


def same(actual, expected, label):
    if isinstance(expected, dict):
        require(isinstance(actual, dict) and actual.keys() == expected.keys(), f"keys differ: {label}")
        for key in expected:
            same(actual[key], expected[key], f"{label}.{key}")
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(actual) == len(expected), f"length differs: {label}")
        for i, (a, e) in enumerate(zip(actual, expected)):
            same(a, e, f"{label}[{i}]")
    elif isinstance(expected, float):
        require(isinstance(actual, (float, int)) and math.isfinite(actual)
                and math.isclose(actual, expected, rel_tol=1e-11, abs_tol=1e-10),
                f"value differs: {label}: {actual} != {expected}")
    else:
        require(actual == expected, f"value differs: {label}: {actual} != {expected}")


def check_preparation(folder):
    plan = read_json(folder / "plan.json")
    require(plan["revision"] == REVISION, "wrong LLVM revision")
    require(plan["source_archive_sha256"] == SOURCE_SHA, "wrong zlib source hash")
    require(plan["tests"] == list(TESTS) and plan["variants"] == list(VARIANTS), "plan matrix changed")
    require(plan["plan_sha256"] == sha(ROOT / "experiments/real-zlib/PLAN.md"), "saved plan differs")
    require(plan["script_sha256"] == sha(ROOT / "experiments/real-zlib/run.py"), "saved runner differs")
    require(plan["driver_sha256"] == sha(ROOT / "experiments/real-zlib/driver.c"), "saved driver differs")
    require(sha(ROOT / "experiments/real-zlib/vendor/zlib-1.3.1.tar.gz") == SOURCE_SHA,
            "packaged upstream source archive differs")
    for version in ("upstream-version.txt", "modified-version.txt"):
        require(REVISION in (folder / version).read_text(), f"tool version differs: {version}")
    meta = read_json(folder / "inputs.json")
    require(set(meta) == set(INPUTS), "input manifest is incomplete")
    manifest = read_json(folder / "hashes.json")
    expected_files = {"zbench", "train-a.fdata", "train-b.fdata", "merged.fdata"}
    expected_files.update("inputs/" + name for name in INPUTS)
    expected_files.update("variants/" + name for name in ALL_VARIANTS)
    require(set(manifest) == expected_files, "artifact manifest is incomplete or changed")
    for name, digest in manifest.items():
        path = folder / name
        require(path.is_file(), f"missing artifact: {path}")
        require(sha(path) == digest, f"artifact hash differs: {path}")
    for name, info in meta.items():
        path = folder / "inputs" / name
        require(info["size"] == path.stat().st_size, f"input size differs: {name}")
        require(info["sha256"] == manifest["inputs/" + name], f"input hash differs: {name}")
    require(len({meta[name]["sha256"] for name in INPUTS}) == len(INPUTS), "train/test inputs duplicate")
    environment = read_json(folder / "environment.json")
    require(environment["revision"] == REVISION, "environment revision differs")
    require(environment["initial_program_sha256"] == manifest["zbench"], "original binary hash differs")
    for suffix in "ab":
        require(elf_text(folder / "variants" / ("single-" + suffix)) ==
                elf_text(folder / "variants" / ("upstream-" + suffix)),
                f"disabled option differs from upstream: {suffix}")
    require(elf_text(folder / "variants/none") == elf_text(folder / "variants/none-b"),
            "no-reorder code depends on primary profile")
    checks = read_csv(folder / "checks.csv")
    seen = Counter()
    for row in checks:
        name, variant, repeats = row["input"], row["variant"], int(row["rounds"])
        require(name in INPUTS and variant in ALL_VARIANTS and repeats == 1, "invalid preparation case")
        require(row["verified_output"] == expected_output(meta[name], repeats), "preparation output differs")
        seen[name, variant] += 1
    require(seen == Counter({(name, variant): 1 for name in INPUTS for variant in ALL_VARIANTS}),
            "missing or duplicate preparation case")
    repeats = read_json(folder / "rounds.json")
    calibration = read_json(folder / "calibration.json")
    require(set(calibration) == set(TESTS), "calibration inputs differ")
    for name, item in calibration.items():
        samples = item["elapsed_ns"]
        require(item["calibration_repetitions"] == 5 and len(samples) == 3
                and all(isinstance(n, int) and n > 0 for n in samples), "invalid calibration")
        frozen = max(1, math.ceil(300_000_000 * 5 / statistics.median(samples)))
        require(item["frozen_repetitions"] == frozen == repeats[name], "repeat calibration differs")
    print(f"Verified {len(checks)} preparation outputs, {len(manifest)} artifact hashes, and .text controls")
    return meta


def expected_sequence():
    for batch in (1, 2):
        for repeat in range(2):
            for name in TESTS:
                for position, variant in enumerate(VARIANTS):
                    yield "warmup", batch, repeat, name, position, variant
        for repeat in range(12):
            for name in TESTS[repeat % 4:] + TESTS[:repeat % 4]:
                shift = (repeat + TESTS.index(name) + batch - 1) % len(VARIANTS)
                order = VARIANTS[shift:] + VARIANTS[:shift]
                if repeat >= 6:
                    order = tuple(reversed(order))
                for position, variant in enumerate(order):
                    yield "measure", batch, repeat, name, position, variant


def check_decision(folder):
    evidence_path = folder / "decision-evidence.json"
    if not evidence_path.exists():
        print("No saved branch-case artifact: concrete branch reconstruction was not checked")
        return
    evidence = read_json(evidence_path)
    for name, digest in evidence["evidence_sha256"].items():
        require(sha(folder / name) == digest, f"decision evidence hash differs: {name}")
    function = evidence["function_profile_name"]
    for label in "ab":
        counts, raw = {}, []
        for line in (folder / f"train-{label}.fdata").read_text().splitlines():
            fields = line.split()
            if (len(fields) == 8 and fields[1] == fields[4] == function
                    and int(fields[2], 16) == 0x2b8):
                target = int(fields[5], 16)
                counts[target] = counts.get(target, 0) + int(fields[7])
                raw.append(line)
        require(set(counts) == {0x2bc, 0x360}, "decision does not have both explicit edges")
        require(raw == evidence["raw_profile_lines"][label], "decision profile excerpt differs")
        same(evidence["profile_counts"][label], {
            "original_successor": counts[0x2bc], "candidate_successor": counts[0x360],
            "candidate_fraction": counts[0x360] / sum(counts.values())}, f"decision.counts.{label}")
    require(evidence["profile_counts"]["a"]["candidate_fraction"] > .5 >
            evidence["profile_counts"]["b"]["candidate_fraction"], "decision directions do not reverse")

    def code_at(binary, address, size):
        start, text = elf_text(binary)
        offset = address - start
        require(0 <= offset and offset + size <= len(text), "decision address outside .text")
        return text[offset:offset + size]

    def cbz_target(binary, address, nonzero):
        word = struct.unpack("<I", code_at(binary, address, 4))[0]
        require(word & 0xff00001f == (0x35000008 if nonzero else 0x34000008),
                f"decision is not expected cbz/cbnz w8: {binary}")
        immediate = (word >> 5) & 0x7ffff
        if immediate & (1 << 18):
            immediate -= 1 << 19
        return address + immediate * 4

    original, single, guard = folder / "zbench", folder / "variants/single-a", folder / "variants/guard-a"
    require(cbz_target(original, 0x404c28, False) == 0x404cd0, "original branch differs")
    require(cbz_target(single, 0x801f98, True) == 0x802270, "single-a branch differs")
    require(cbz_target(guard, 0x80220c, False) == 0x8022b4, "guard-a branch differs")
    # Compare straight-line body instructions, so the successor mapping is also
    # checked against ELF bytes, not inferred solely from branch polarity.
    require(code_at(original, 0x404c2c, 12) == code_at(single, 0x802270, 12) ==
            code_at(guard, 0x802210, 12), "literal-output successor mapping differs")
    require(code_at(original, 0x404cd0, 24) == code_at(single, 0x801f9c, 24) ==
            code_at(guard, 0x8022b4, 24), "pending-flag successor mapping differs")
    print("Verified concrete deflate_slow direction reversal and original/single/guard branch bytes")


def recompute_summary(lookup, meta, repeats):
    data, batch_data, comparisons = {}, {}, {}
    rng = random.Random(20261204)
    for name in TESTS:
        data[name] = {}
        batch_data[name] = {str(b): {} for b in (1, 2)}
        for variant in VARIANTS:
            values = [lookup[name, b, r, variant] / 1e6 for b in (1, 2) for r in range(12)]
            data[name][variant] = stats(values)
            data[name][variant]["mib_per_s"] = (meta[name]["size"] * repeats[name] /
                                               1024**2 / (data[name][variant]["median"] / 1000))
            for b in (1, 2):
                batch_data[name][str(b)][variant] = stats(
                    [lookup[name, b, r, variant] / 1e6 for r in range(12)])
        comparisons[name] = {}
        for guard in ("guard-a", "guard-b"):
            for baseline in BASELINES:
                pairs = [[100 * (lookup[name, b, r, guard] / lookup[name, b, r, baseline] - 1)
                          for r in range(12)] for b in (1, 2)]
                pooled_bootstrap = []
                for _ in range(10000):
                    sample = []
                    for batch in pairs:
                        sample.extend(rng.choices(batch, k=12))
                    pooled_bootstrap.append(statistics.median(sample))
                pooled_bootstrap.sort()
                batch_intervals = []
                for batch in pairs:
                    samples = sorted(statistics.median(rng.choices(batch, k=12)) for _ in range(10000))
                    batch_intervals.append([samples[249], samples[9749]])
                comparisons[name][guard + "/" + baseline] = {
                    "paired_percent": stats(pairs[0] + pairs[1]),
                    "ci95": [pooled_bootstrap[249], pooled_bootstrap[9749]],
                    "batch_medians": [statistics.median(batch) for batch in pairs],
                    "batch_ci95": batch_intervals,
                    "primary_comparison": baseline == "single-" + guard[-1],
                }
    losses = {v: {name: 100 * (data[name][v]["median"] /
                               min(data[name][b]["median"] for b in BASELINES) - 1)
                  for name in TESTS} for v in VARIANTS}
    batch_losses = {str(b): {v: {
        name: 100 * (batch_data[name][str(b)][v]["median"] /
                     min(batch_data[name][str(b)][base]["median"] for base in BASELINES) - 1)
        for name in TESTS} for v in VARIANTS} for b in (1, 2)}
    return {"times_ms": data, "batch_times_ms": batch_data, "comparisons": comparisons,
            "loss_to_best_baseline_percent": losses,
            "worst_loss_percent": {v: max(items.values()) for v, items in losses.items()},
            "batch_loss_to_best_baseline_percent": batch_losses,
            "batch_worst_loss_percent": {
                b: {v: max(items.values()) for v, items in variants.items()}
                for b, variants in batch_losses.items()}}


def check_measurements(folder, meta):
    repeats = read_json(folder / "rounds.json")
    require(set(repeats) == set(TESTS) and all(isinstance(n, int) and n > 0 for n in repeats.values()),
            "invalid frozen repeat counts")
    state = read_json(folder / "measurement-state.json")
    for batch in (1, 2):
        require(state[f"batch{batch}_end_epoch"] > state[f"batch{batch}_start_epoch"], "invalid batch interval")
        require(state[f"batch{batch}_effective_affinity"] == [state[f"batch{batch}_cpu"]], "CPU affinity differs")
        require(state[f"batch{batch}_cpu"] in state[f"batch{batch}_initial_affinity"], "invalid selected CPU")
    require(state["batch2_start_epoch"] - state["batch1_end_epoch"] >= 60, "batch separation below 60 seconds")
    rows = read_csv(folder / "timings.csv")
    expected = list(expected_sequence())
    require(len(rows) == len(expected), f"wrong run count: {len(rows)} != {len(expected)}")
    lookup, positions = {}, Counter()
    for row, sequence in zip(rows, expected):
        actual = (row["phase"], int(row["batch"]), int(row["round"]), row["input"],
                  int(row["position"]), row["variant"])
        require(actual == sequence, f"run order differs: {actual} != {sequence}")
        phase, batch, repeat, name, position, variant = actual
        require(int(row["repetitions"]) == repeats[name], "work differs between variants")
        require(int(row["elapsed_ns"]) > 0, "nonpositive elapsed time")
        require(row["verified_output"] == expected_output(meta[name], repeats[name]), "timed output differs")
        if phase == "measure":
            lookup[name, batch, repeat, variant] = int(row["elapsed_ns"])
            positions[name, batch, variant, position] += 1
    require(set(positions.values()) == {2}, "execution positions are not balanced")
    expected_summary = recompute_summary(lookup, meta, repeats)
    saved = read_json(folder / "summary.json")
    require(set(saved) == set(expected_summary) | {"method", "note"}, "unexpected summary schema")
    for key, value in expected_summary.items():
        same(saved[key], value, key)
    require("oracle" in saved["note"] and "unadjusted" in saved["note"], "missing statistical interpretation")
    print(f"Verified {len(rows)} timed outputs ({len(lookup)} formal), balanced order, paired statistics, and all intervals")
    print("This is evidence consistency checking, not a new performance measurement or proof of benefit.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT / "experiments/real-zlib/results")
    parser.add_argument("--prepared-only", action="store_true", help="check preparation evidence before measurement")
    args = parser.parse_args()
    meta = check_preparation(args.folder.resolve())
    check_decision(args.folder.resolve())
    if not args.prepared_only:
        check_measurements(args.folder.resolve(), meta)


if __name__ == "__main__":
    main()
