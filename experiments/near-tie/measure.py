import argparse
import csv
import hashlib
import json
import os
import platform
import random
import subprocess
import time
from datetime import datetime
from pathlib import Path
from statistics import median, quantiles
from zoneinfo import ZoneInfo


LAYOUTS = ("layout-51-49", "layout-49-51")
TEST_INPUTS = ("test-51-49", "test-49-51")


def quartiles(samples):
    q1, _, q3 = quantiles(samples, n=4, method="inclusive")
    return {"median": median(samples), "q1": q1, "q3": q3}


def pair_delta(pair):
    return 100 * (pair[LAYOUTS[1]] / pair[LAYOUTS[0]] - 1)


def bootstrap_interval(groups):
    rng = random.Random(20261121)
    medians = [median([value for group in groups
                       for value in rng.choices(group, k=len(group))])
               for _ in range(10_000)]
    q = quantiles(medians, n=40, method="inclusive")
    return [q[0], q[-1]]


def summarize(alternating, jitter):
    results = {}
    for test in TEST_INPUTS:
        batches = alternating[test]
        paired_deltas = [[pair_delta(pair) for pair in batch] for batch in batches]
        by_layout = {layout: quartiles([pair[layout] / 1_000_000
                                       for batch in batches for pair in batch])
                     for layout in LAYOUTS}
        results[test] = {
            "milliseconds": by_layout,
            "percent_from_medians": 100 * (by_layout[LAYOUTS[1]]["median"] /
                                          by_layout[LAYOUTS[0]]["median"] - 1),
            "paired_delta_percent": quartiles([x for batch in paired_deltas for x in batch]),
            "paired_median_bootstrap_95_percent": bootstrap_interval(paired_deltas),
            "batch_median_delta_percent": [median(batch) for batch in paired_deltas],
            "same_binary_delta_percent": quartiles(jitter[test]),
            "same_binary_median_absolute_percent": median(map(abs, jitter[test])),
        }
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("--pairs", type=int, default=32, help="A/B pairs per input")
    parser.add_argument("--repetitions", type=int, default=600, help="traversals per run")
    args = parser.parse_args()
    if args.pairs < 8 or args.pairs % 8 or args.repetitions < 1:
        parser.error("pairs must be a positive multiple of eight; repetitions must be positive")

    root = args.run_directory.resolve()
    manifest = json.loads((root / "inputs.json").read_text())
    for test in TEST_INPUTS:
        payload = (root / f"{test}.bin").read_bytes()
        if hashlib.sha256(payload).hexdigest() != manifest[test]["sha256"]:
            raise SystemExit(f"Input hash mismatch for {test}")
    subprocess.run(["sha256sum", "-c", "build-checksums.sha256"], cwd=root, check=True)

    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    alternating = {test: [[], []] for test in TEST_INPUTS}
    jitter = {test: [] for test in TEST_INPUTS}
    beijing = ZoneInfo("Asia/Shanghai")
    started = datetime.now(beijing).isoformat(timespec="seconds")

    with (root / "timings.csv").open("x", newline="") as log:
        writer = csv.writer(log)
        writer.writerow(["phase", "batch", "pair", "test_input", "position", "layout",
                         "repetitions", "elapsed_ns", "checksum"])

        def run_pair(phase, batch, pair, test, layouts):
            elapsed = []
            expected = manifest[test]["sum_once"] * args.repetitions
            for position, layout in enumerate(layouts, 1):
                command = [str(root / layout), str(root / f"{test}.bin"), str(args.repetitions)]
                start = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
                result = subprocess.run(command, stdout=subprocess.PIPE, check=True, timeout=60)
                duration = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) - start
                if result.stdout != f"sum={expected}\n".encode():
                    raise SystemExit(f"Checksum mismatch for {layout} on {test}: {result.stdout!r}")
                writer.writerow([phase, batch, pair, test, position, layout,
                                 args.repetitions, duration, expected])
                log.flush()
                elapsed.append(duration)
            return elapsed

        for batch in (1, 2):
            for warmup in range(1, 4):
                for test in TEST_INPUTS:
                    run_pair("warmup", batch, warmup, test, LAYOUTS)

            for pair in range(1, args.pairs // 2 + 1):
                tests = TEST_INPUTS if pair % 2 else TEST_INPUTS[::-1]
                for test in tests:
                    order = LAYOUTS if (pair + TEST_INPUTS.index(test)) % 2 else LAYOUTS[::-1]
                    durations = run_pair("alternating", batch, pair, test, order)
                    alternating[test][batch - 1].append(dict(zip(order, durations)))
                    if pair % 4 == 0:
                        first, second = run_pair("same-binary", batch, pair, test, (LAYOUTS[0],) * 2)
                        jitter[test].append(100 * (second / first - 1))
            print(f"Batch {batch} complete", flush=True)

    output = {
        "started_beijing_time": started,
        "finished_beijing_time": datetime.now(beijing).isoformat(timespec="seconds"),
        "kernel": platform.release(),
        "architecture": platform.machine(),
        "guest_cpu": cpu,
        "clock": "CLOCK_MONOTONIC_RAW",
        "pairs_per_input": args.pairs,
        "repetitions_per_run": args.repetitions,
        "results": summarize(alternating, jitter),
    }
    (root / "summary.json").write_text(json.dumps(output, indent=2) + "\n")
    subprocess.run(["sha256sum", "-c", "build-checksums.sha256"], cwd=root, check=True)


if __name__ == "__main__":
    main()
