#!/usr/bin/env python3
"""Verify the separate uniform-length zlib confirmation against frozen originals.

This does not execute any measured binary. Original-round checks remain strict;
the confirmation has its own provenance, repetition-multiplier and A/A checks.
"""
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import check_revision_results as original


ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiments/real-zlib"


def verify_preparation(folder, source):
    meta = original.check_preparation(source)
    plan = original.read_json(folder / "plan.json")
    original.require(plan["mode"] == "uniform-length-confirmation" and plan["factor"] == 5,
                     "confirmation is not the fixed uniform 5x experiment")
    original.require(plan["revision"] == original.REVISION, "confirmation revision differs")
    original.require(plan["tests"] == list(original.TESTS) and
                     plan["variants"] == list(original.VARIANTS), "confirmation matrix changed")
    for field, name in [("confirmation_plan_sha256", "CONFIRMATION_PLAN.md"),
                        ("script_sha256", "confirm.py"),
                        ("base_script_sha256", "run.py"),
                        ("driver_sha256", "driver.c")]:
        original.require(plan[field] == original.sha(EXPERIMENT / name), f"confirmation source differs: {name}")
    source_plan = original.read_json(source / "plan.json")
    original.require(plan["base_script_sha256"] == source_plan["script_sha256"],
                     "confirmation silently changed the original runner")
    for name in ("plan", "summary", "rounds", "calibration"):
        actual = original.sha(folder / ("source-" + name + ".json"))
        expected = original.sha(source / (name + ".json"))
        original.require(actual == expected, f"original {name} was not preserved")
        if name != "calibration":
            original.require(plan["source_" + name + "_sha256"] == expected,
                             f"confirmation does not bind original {name}")
    original.require(plan["source_summary_sha256"] in (EXPERIMENT / "CONFIRMATION_PLAN.md").read_text(),
                     "confirmation plan does not identify this original summary")
    for name in ("hashes.json", "inputs.json", "checks.csv", "environment.json"):
        original.require((folder / name).read_bytes() == (source / name).read_bytes(),
                         f"original metadata changed: {name}")
    original.require(plan["source_hashes_sha256"] == original.sha(source / "hashes.json"),
                     "confirmation artifact manifest differs from original")
    hashes = original.read_json(source / "hashes.json")
    for name, digest in hashes.items():
        original.require(original.sha(folder / name) == digest, f"confirmation artifact changed: {name}")
    source_rounds = original.read_json(source / "rounds.json")
    rounds = original.read_json(folder / "rounds.json")
    original.require(rounds == {name: n * 5 for name, n in source_rounds.items()},
                     "confirmation task counts are not uniformly 5x")
    original.require(plan["aa_checkpoints"] == [4, 8, 12] and plan["aa_variant"] == "single-a",
                     "confirmation A/A plan changed")
    metadata_names = {"inputs.json", "hashes.json", "rounds.json", "source-plan.json",
                      "source-summary.json", "source-rounds.json", "source-calibration.json"}
    original.require(set(plan["metadata_sha256"]) == metadata_names, "frozen metadata set differs")
    for name, digest in plan["metadata_sha256"].items():
        original.require(original.sha(folder / name) == digest, f"frozen metadata hash differs: {name}")
    print("Verified confirmation plan, unchanged 19 artifacts, frozen original evidence, and uniform 5x task counts")
    return meta, rounds


def verify_noise(folder, meta, rounds):
    rows = original.read_csv(folder / "noise.csv")
    sequence = [(b, checkpoint, name, side) for b in (1, 2) for checkpoint in (4, 8, 12)
                for name in original.TESTS for side in ("first", "second")]
    original.require(len(rows) == len(sequence) == 48, "confirmation A/A run count differs")
    lookup = {}
    for row, expected in zip(rows, sequence):
        actual = int(row["batch"]), int(row["checkpoint"]), row["input"], row["side"]
        original.require(actual == expected, f"confirmation A/A sequence differs: {actual}")
        name = row["input"]
        original.require(row["variant"] == "single-a", "confirmation A/A binary differs")
        original.require(int(row["repetitions"]) == rounds[name], "confirmation A/A task count differs")
        original.require(int(row["elapsed_ns"]) > 0, "confirmation A/A elapsed time is invalid")
        original.require(row["verified_output"] == original.expected_output(meta[name], rounds[name]),
                         "confirmation A/A output differs")
        lookup[actual] = int(row["elapsed_ns"])
    data = {}
    for name in original.TESTS:
        ratios = [100 * (lookup[b, checkpoint, name, "second"] /
                         lookup[b, checkpoint, name, "first"] - 1)
                  for b in (1, 2) for checkpoint in (4, 8, 12)]
        data[name] = dict(original.stats(ratios), minimum=min(ratios), maximum=max(ratios), pairs=6)
    saved = original.read_json(folder / "noise-summary.json")
    original.require(set(saved) == {"paired_percent", "note"}, "confirmation A/A summary schema differs")
    original.same(saved["paired_percent"], data, "confirmation A/A summary")
    original.require("diagnostic only" in saved["note"], "A/A interpretation omits its limitation")
    print("Verified 48 separately recorded A/A outputs, adjacent pairs, and diagnostic summary")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=EXPERIMENT / "confirmation")
    parser.add_argument("--base", type=Path, default=EXPERIMENT / "results")
    parser.add_argument("--prepared-only", action="store_true")
    args = parser.parse_args()
    folder, source = args.folder.resolve(), args.base.resolve()
    meta, rounds = verify_preparation(folder, source)
    if not args.prepared_only:
        first_state = original.read_json(source / "measurement-state.json")
        confirmation_state = original.read_json(folder / "measurement-state.json")
        original.require(confirmation_state["batch1_start_epoch"] > first_state["batch2_end_epoch"],
                         "confirmation does not follow the completed original experiment")
        for batch in (1, 2):
            original.require(confirmation_state[f"batch{batch}_cpu"] == first_state[f"batch{batch}_cpu"],
                             "confirmation changed the selected virtual CPU")
        original.check_measurements(folder, meta)
        verify_noise(folder, meta, rounds)


if __name__ == "__main__":
    main()
