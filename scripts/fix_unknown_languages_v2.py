"""Fix remaining 'unknown' language labels using extension + repo/source fallback.

This is a more aggressive follow-up to fix_unknown_languages.py:
1. Use an extended filename-extension map (Lua, Cython, Arduino/C++, Kotlin script,
   TypeScript modules, Flow, Jison, GraphQL, Civet, OCaml lexers, Yacc, etc.).
2. If the patch only contains config/data files, fall back to the majority known
   language for the same repo.
3. If the repo has no known language (e.g., harbor-native aggregator), fall back
   to the majority known language for the source.
4. Special-case a few senior_swe_bench project slugs (plausible -> elixir).
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

EXT_MAP = {
    ".py": "python", ".pyi": "python", ".pyx": "python", ".pxd": "python",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript",
    ".js": "javascript", ".jsx": "javascript", ".flow": "javascript",
    ".jison": "javascript", ".graphql": "javascript",
    ".go": "go",
    ".rs": "rust",
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin",
    ".c": "c", ".h": "c", ".y": "c",
    ".cpp": "c++", ".cc": "c++", ".cxx": "c++", ".hpp": "c++",
    ".cppm": "c++", ".ino": "c++",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".cs": "c#",
    ".dart": "dart",
    ".scala": "scala",
    ".clj": "clojure", ".cljc": "clojure",
    ".hs": "haskell", ".lhs": "haskell",
    ".ex": "elixir", ".exs": "elixir",
    ".ml": "ocaml", ".mli": "ocaml", ".mll": "ocaml",
    ".re": "reason", ".rei": "reason",
    ".erl": "erlang",
    ".purs": "purescript",
    ".lua": "lua",
    ".civet": "civet", ".hera": "civet",
    ".sql": "sql",
    ".r": "r",
    ".m": "objective-c",
    ".mm": "objective-c",
}

CONFIG_DOC_EXTS = {
    ".md", ".txt", ".rst", ".adoc", ".rdoc", ".textile",
    ".yml", ".yaml", ".json", ".toml", ".lock",
    ".gitignore", ".editorconfig", ".github",
    ".xml", ".properties", ".gradle", ".pro",
    ".cmake", ".bzl", ".bazel", ".bazelrc", ".in",
    ".mod", ".sum", ".nix", ".cabal", ".freeze",
}

PROJECT_LANG_HINTS = {
    "plausible": "elixir",
}


def _ext_lang(filename: str) -> str | None:
    for ext, lang in EXT_MAP.items():
        if filename.endswith(ext):
            return lang
    return None


def _langs_from_patch(patch: str) -> set[str]:
    langs: set[str] = set()
    files = re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)
    for f in files:
        lang = _ext_lang(f)
        if lang:
            langs.add(lang)
    return langs


def _code_langs_from_patch(patch: str) -> set[str]:
    """Like _langs_from_patch but ignore obvious config/doc files."""
    langs: set[str] = set()
    files = re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)
    for f in files:
        base = Path(f).name
        ext = Path(f).suffix
        if ext in CONFIG_DOC_EXTS or any(base.endswith(e) for e in CONFIG_DOC_EXTS):
            continue
        if "." not in base:
            continue
        lang = _ext_lang(f)
        if lang:
            langs.add(lang)
    return langs


def _project_hint(instance_id: str, problem_statement: str) -> str | None:
    text = f"{instance_id} {problem_statement}".lower()
    for slug, lang in PROJECT_LANG_HINTS.items():
        if slug in text:
            return lang
    return None


def main() -> None:
    repo_lang_counts: dict[str, Counter[str]] = defaultdict(Counter)
    source_lang_counts: dict[str, Counter[str]] = defaultdict(Counter)
    unknown_paths: list[Path] = []

    # First pass: collect language distributions and locate unknowns.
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

            source = path.parent.name.replace("ahlhbench_", "")
            lang = (inst.language or "").lower()
            if lang and lang != "unknown":
                repo_lang_counts[inst.repo][lang] += 1
                source_lang_counts[source][lang] += 1
            elif lang == "unknown" or not lang or not inst.languages:
                unknown_paths.append(path)

    updated = 0
    unchanged = 0
    before_counts: Counter[str] = Counter()
    after_counts: Counter[str] = Counter()

    for path in unknown_paths:
        try:
            inst = LongContextInstance.model_validate_json(path.read_text())
        except Exception:
            continue

        before_counts[inst.language] += 1

        # 1. Patch code extensions
        langs = _code_langs_from_patch(inst.patch) or _langs_from_patch(inst.patch)

        # 2. Project name / instruction hint
        if not langs:
            hint = _project_hint(inst.instance_id, inst.problem_statement or "")
            if hint:
                langs = {hint}

        # 3. Repo majority
        if not langs:
            repo_counts = repo_lang_counts.get(inst.repo, Counter())
            if repo_counts:
                langs = {repo_counts.most_common(1)[0][0]}

        # 4. Source majority
        if not langs:
            source = path.parent.name.replace("ahlhbench_", "")
            source_counts = source_lang_counts.get(source, Counter())
            if source_counts:
                langs = {source_counts.most_common(1)[0][0]}

        if not langs:
            unchanged += 1
            continue

        primary = sorted(langs)[0]
        inst.language = primary
        inst.languages = sorted(langs)
        path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
        updated += 1
        after_counts[primary] += 1

    print(f"Scanned {len(unknown_paths)} unknown instances; updated {updated}; still unknown {unchanged}.")
    if before_counts:
        print("Before:", dict(sorted(before_counts.items(), key=lambda x: -x[1])))
    if after_counts:
        print("After:", dict(sorted(after_counts.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
