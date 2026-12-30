"""Draw a fixed 500-character review queue from a curated target list."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from hanfont.coverage import read_inventory


def select(targets, corpus, common, risk, seed):
    pool = set(targets)
    if len(pool) < 500:
        raise ValueError(f"Need 500 distinct targets, got {len(pool)}")
    rows = []

    def rank(c):
        return sha256(f"{seed}/{c}".encode()).digest(), ord(c)

    def take(group, candidates, limit, key=rank):
        for c in sorted(pool.intersection(candidates), key=key)[:limit]:
            pool.remove(c)
            rows.append(dict(char=c, codepoint=f"U+{ord(c):04X}", group=group,
                             frequency=corpus[c], common=c in common, risk=c in risk))

    # Select difficult forms before frequency to avoid exhausting that pool.
    take("risk", risk, 75)
    take("frequent", corpus, 200, key=lambda c: (-corpus[c], ord(c)))
    take("common", common, 100)
    take("rare", (c for c in pool if corpus[c] <= 1), 125)
    take("reserve", pool, 500 - len(rows))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    names = ("targets", "corpus", "common", "risk")
    for name in names:
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--seed", default="hanfont-500-v1")
    parser.add_argument("--out", type=Path, default=Path("build/sample500"))
    args = parser.parse_args()
    inputs = {name: read_inventory(getattr(args, name)) for name in names}
    rows = select(*(inputs[name][0] for name in names), seed=args.seed)
    result = dict(schema="hanfont.sample.v1", seed=args.seed,
                  input_sha256={k: v[1] for k, v in inputs.items()},
                  counts=Counter(r["group"] for r in rows), rows=rows)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "sample.txt").write_bytes(("".join(r["char"] for r in rows) + "\n").encode())
    (args.out / "review.json").write_bytes((json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    print(dict(result["counts"]))


if __name__ == "__main__":
    main()
