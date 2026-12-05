import hashlib
import json
import random
from pathlib import Path


def emit_batches(prefix, size, seed, zero_percentages):
    order = list(range(size))
    random.Random(seed).shuffle(order)
    manifest = {}
    for percent in zero_percentages:
        name = f"{prefix}-{percent}-{100 - percent}"
        zero_count = size * percent // 100
        one_count = size - zero_count
        data = bytes(rank >= zero_count for rank in order)
        Path(f"{name}.bin").write_bytes(data)
        manifest[name] = {
            "zero_count": zero_count,
            "one_count": one_count,
            "sum_once": 11 * zero_count + 3 * one_count,
            "sha256": hashlib.sha256(data).hexdigest(),
            "shuffle_seed": seed,
        }
    return manifest


manifest = emit_batches("train", 10_000, 20261119, [51, 49, 95])
manifest.update(emit_batches("test", 200_000, 20261120, [51, 49]))
Path("inputs.json").write_text(json.dumps(manifest, indent=2) + "\n")
