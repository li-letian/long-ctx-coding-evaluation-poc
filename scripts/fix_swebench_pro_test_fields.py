"""Fix FAIL_TO_PASS / PASS_TO_PASS fields in generated SWE-bench Pro instances.

The initial run stored these fields as lists of characters because the parquet
columns are JSON strings and the adapter called list() on the string. This
script reconstructs the original string, parses it as JSON, and rewrites the
instance files.
"""

from __future__ import annotations

import json
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_pro"


def _reconstruct(value) -> list[str]:
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
    else:
        parsed = value
    if isinstance(parsed, list) and parsed and all(isinstance(c, str) and len(c) == 1 for c in parsed):
        # Character-list artifact; reconstruct the original JSON string and parse it.
        raw = "".join(parsed)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return []
    return parsed if isinstance(parsed, list) else []


def main() -> None:
    fixed = 0
    for path in DATA_DIR.glob("*.json"):
        if path.name == "summary.json":
            continue
        data = json.loads(path.read_text())
        f2p = data.get("FAIL_TO_PASS", "[]")
        p2p = data.get("PASS_TO_PASS", "[]")
        new_f2p = _reconstruct(f2p)
        new_p2p = _reconstruct(p2p)
        data["FAIL_TO_PASS"] = json.dumps(new_f2p)
        data["PASS_TO_PASS"] = json.dumps(new_p2p)
        path.write_text(json.dumps(data, indent=2) + "\n")
        fixed += 1
    print(f"Fixed {fixed} instances in {DATA_DIR}")


if __name__ == "__main__":
    main()
