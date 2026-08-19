"""Merge partial LLM probe results into a single file."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def main() -> None:
    merged: dict[str, dict] = {}
    # Also include the old incremental output if it exists
    for name in ["llm_probe_results.json"] + [f"llm_probe_part{i}.json" for i in range(7)]:
        path = DATA_DIR / name
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text())
            for row in data:
                inst_id = row["instance_id"]
                # Prefer records with more probes if duplicates exist
                existing = merged.get(inst_id)
                if existing is None or row.get("num_probes", 0) > existing.get("num_probes", 0):
                    merged[inst_id] = row
        except Exception as e:
            print(f"Warning: failed to read {path}: {e}", file=sys.stderr)

    output_path = DATA_DIR / "llm_probe_results.json"
    results = sorted(merged.values(), key=lambda r: r["instance_id"])
    output_path.write_text(json.dumps(results, indent=2) + "\n")
    print(f"Merged {len(results)} unique results into {output_path}")


if __name__ == "__main__":
    main()
