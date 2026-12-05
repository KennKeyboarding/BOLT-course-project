#!/usr/bin/env python3
"""Check saved checksums, profile hashes, pairing, and summary from the raw CSV."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

from experiment import summarize


def read_csv(path):
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def check_timing(folder, evidence):
    rows = read_csv(folder / "timings.csv")
    report = json.loads((folder / "summary.json").read_text())
    grouped = defaultdict(list)
    for row in rows:
        case, name = row["case"], row["test_input"]
        expected = evidence[case]["datasets"][name]["sum_once"]
        assert int(row["checksum"]) == expected * int(row["repetitions"]) % (1 << 64)
        assert int(row["elapsed_ns"]) > 0
        assert int(row["repetitions"]) == report["repetitions"]
        key = case, name, row["phase"], int(row["batch"]), int(row["pair"])
        grouped[key].append(row)
    batches = defaultdict(lambda: [[], []])
    repeats = defaultdict(list)
    for (case, name, phase, batch, pair), samples in grouped.items():
        assert batch in (1, 2)
        assert [int(s["position"]) for s in samples] == [1, 2]
        modes = [s["mode"] for s in samples]
        values = [int(s["elapsed_ns"]) for s in samples]
        key = case + "/" + name
        if phase == "alternating":
            assert sorted(modes) == ["off", "on"]
            batches[key][batch - 1].append(dict(zip(modes, values)))
        elif phase == "same-binary":
            assert modes == ["off", "off"]
            repeats[key].append(100 * (values[1] / values[0] - 1))
        else:
            assert phase == "warmup" and modes == ["off", "on"]
    assert set(batches) == set(report["results"])
    for key, values in batches.items():
        assert [len(batch) for batch in values] == [report["pairs_per_input"] // 2] * 2
        assert summarize(values, repeats[key]) == report["results"][key]
    print(f"{folder}: verified {len(rows)} timed outputs, pairs, and exact summary")


def main():
    root = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).resolve().parents[1] / "results"
    evidence = json.loads((root / "layouts.json").read_text())
    checks = read_csv(root / "checks.csv")
    for row in checks:
        expected = evidence[row["case"]]["datasets"][row["input"]]["sum_once"]
        assert int(row["checksum"]) == expected * int(row["repetitions"]) % (1 << 64)
    for case, info in evidence.items():
        for name, profile in info["branch_profiles"].items():
            actual = hashlib.sha256((root / case / (name + ".fdata")).read_bytes()).hexdigest()
            assert actual == profile["sha256"]
    print(f"Verified {len(checks)} preparatory output checks and all independent profile hashes")
    check_timing(root, evidence)
    if (root / "long-run" / "timings.csv").exists():
        check_timing(root / "long-run", evidence)


if __name__ == "__main__":
    main()
