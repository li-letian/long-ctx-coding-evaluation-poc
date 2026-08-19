"""Fix 'Unknown' language labels in existing AHLHBench instances.

Scans all data/ahlhbench_*/ instance JSONs. For instances where language is
'Unknown' or languages is empty, re-derives the language from patch file
extensions using the same mapping as extractor/pr_miner.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

EXT_MAP = {
    ".py": "python", ".pyi": "python",
    ".ts": "typescript", ".tsx": "typescript",
    ".js": "javascript", ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java", ".kt": "kotlin",
    ".c": "c", ".h": "c",
    ".cpp": "c++", ".cc": "c++", ".cxx": "c++", ".hpp": "c++",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".cs": "c#",
    ".dart": "dart",
    ".scala": "scala",
    ".clj": "clojure", ".cljc": "clojure",
    ".hs": "haskell", ".lhs": "haskell",
    ".ex": "elixir", ".exs": "elixir",
    ".ml": "ocaml", ".mli": "ocaml",
    ".re": "reason", ".rei": "reason",
    ".erl": "erlang",
    ".purs": "purescript",
}


def _langs_from_patch(patch: str) -> set[str]:
    langs: set[str] = set()
    files = re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)
    for f in files:
        for ext, lang in EXT_MAP.items():
            if f.endswith(ext):
                langs.add(lang)
                break
    return langs


def _langs_from_files(files: list[str]) -> set[str]:
    langs: set[str] = set()
    for f in files:
        for ext, lang in EXT_MAP.items():
            if f.endswith(ext):
                langs.add(lang)
                break
    return langs


def main() -> None:
    updated = 0
    scanned = 0
    before_counts: dict[str, int] = {}
    after_counts: dict[str, int] = {}

    for subdir in sorted(DATA_DIR.glob("ahlhbench_*")):
        if not subdir.is_dir():
            continue
        for path in sorted(subdir.rglob("*.json")):
            if path.name.endswith("_summary.json") or path.name == "summary.json":
                continue
            try:
                inst = LongContextInstance.model_validate_json(path.read_text())
            except Exception:
                continue
            scanned += 1

            lang_lower = (inst.language or "").lower()
            if lang_lower != "unknown" and inst.languages:
                continue

            before_counts[inst.language] = before_counts.get(inst.language, 0) + 1

            langs = _langs_from_patch(inst.patch) or _langs_from_files(inst.files_involved or [])
            if not langs:
                continue

            primary = sorted(langs)[0]
            inst.language = primary
            inst.languages = sorted(langs)
            path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
            updated += 1
            after_counts[primary] = after_counts.get(primary, 0) + 1

    print(f"Scanned {scanned} instances; updated {updated} language labels.")
    if before_counts:
        print("Before:", dict(sorted(before_counts.items(), key=lambda x: -x[1])))
    if after_counts:
        print("After:", dict(sorted(after_counts.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
