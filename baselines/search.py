# Copyright (c) 2026 ByteDance Ltd. and/or its affiliates
# SPDX-License-Identifier: MIT

"""Search every exported raw historical record; paginate without a top-k pool cap."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

try:
    from baselines.retrieval import rank
except ModuleNotFoundError:  # copied alongside retrieval.py in an agent workspace
    from retrieval import rank


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--full", action="store_true", help="return full records including ALL trajectories")
    parser.add_argument("--strategy", choices=("bm25", "semantic"), default="bm25")
    args = parser.parse_args(argv)
    if args.offset < 0 or args.limit < 1:
        parser.error("offset must be nonnegative and limit positive")
    index = json.loads((args.root / "index.json").read_text(encoding="utf-8"))
    items = []
    for entry in index:
        record = json.loads((args.root / entry["path"]).read_text(encoding="utf-8"))
        items.append({**entry, "text": json.dumps(record, ensure_ascii=False), "record": record})
    ranked = rank(args.query, items, strategy=args.strategy)
    selected = ranked[args.offset:args.offset + args.limit]
    result = {"total": len(ranked), "offset": args.offset, "results": [
        ({"id": item["id"], "path": item["path"], "score": item.get("retrieval_score"),
          **({"record": item["record"]} if args.full else {"task": item["task"]})})
        for item in selected]}
    with (args.root / "access.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(),
                                 "query": args.query, "strategy": args.strategy,
                                 "offset": args.offset, "limit": args.limit,
                                 "full": args.full, "returned_ids": [i["id"] for i in selected]}) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
