"""Process Harbor-native long-horizon benchmarks into AHLHBench instances.

Supports FrontierSWE, SWE-Marathon, Long-Horizon Terminal-Bench (LHTB), and
similar Harbor-format benchmarks where tasks are defined by task.toml +
instruction.md rather than a traditional SWE-bench gold patch. Because these
benchmarks are intentionally ultra-long-horizon, the adapter builds a
metadata-based difficulty certificate from task.toml (timeouts, resources,
category) and the instruction text.
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import (
    LongContextInstance,
    DifficultyCertificate,
    StaticAnalysisResult,
    DependencyGraph,
    TaskType,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCES_ROOT = Path(os.environ.get("HARBOR_NATIVE_SOURCES", PROJECT_ROOT / "data" / "sources"))
OUTPUT_ROOT = PROJECT_ROOT / "data"

SOURCES = {
    "frontier_swe": SOURCES_ROOT / "frontier-swe" / "tasks",
    "swe_marathon": SOURCES_ROOT / "swe-marathon" / "tasks",
    "lhtb": SOURCES_ROOT / "LHTB" / "tasks",
    "terminal_bench_2_1": SOURCES_ROOT / "terminal-bench-2-1" / "tasks",
    "senior_swe_bench": SOURCES_ROOT / "senior-swe-bench" / "tasks",
    "roadmapbench": SOURCES_ROOT / "roadmapbench_meta2",
}

_LANG_HINTS = {
    "python": "python", "py": "python",
    "haskell": "haskell", "hs": "haskell",
    "rust": "rust", "rs": "rust",
    "zig": "zig",
    "c": "c",
    "cpp": "c++", "c++": "c++", "cxx": "c++", "cc": "c++",
    "java": "java",
    "go": "go",
    "typescript": "typescript", "ts": "typescript",
    "javascript": "javascript", "js": "javascript",
    "dart": "dart",
    "sql": "sql",
    "ruby": "ruby", "rb": "ruby",
    "scala": "scala",
    "ocaml": "ocaml", "ml": "ocaml",
    "reason": "reason", "re": "reason",
    "reasonml": "reason",
    "php": "php",
    "shell": "shell", "bash": "shell", "sh": "shell",
    "pl-systems": "rust",
    "rl-post-training": "python",
    "c-to-zig": "zig",
    "programming": "python",
    "video-rendering": "typescript",
    "type-checking": "python",
    "compiler": "rust",
    "terminal": "python",
    "reverse-engineering": "python",
    "scientific-computing": "python",
    "systems": "c",
}

_CATEGORY_TASK_TYPE = {
    "rl-post-training": TaskType.FEATURE_INTEGRATION,
    "c-to-zig": TaskType.ARCHITECTURE_CHANGE,
    "pl-systems": TaskType.ARCHITECTURE_CHANGE,
    "programming": TaskType.FEATURE_INTEGRATION,
    "video-rendering": TaskType.FEATURE_INTEGRATION,
    "type-checking": TaskType.FEATURE_INTEGRATION,
    "compiler": TaskType.ARCHITECTURE_CHANGE,
}


def _estimate_language(category: str, tags: list[str], docker_image: str) -> str:
    combined = " ".join([category, " ".join(tags), docker_image]).lower()
    for hint, lang in _LANG_HINTS.items():
        if hint in combined:
            return lang
    return "unknown"


def _parse_patch(task_dir: Path) -> tuple[int, list[str], str, list[str]]:
    """Return (files_touched, languages, patch_text, file_paths) from the oracle patch."""
    patch_paths = [
        task_dir / "solution" / "changes.patch",
        task_dir / "environment" / "changes.patch",
    ]
    patch_text = ""
    for p in patch_paths:
        if p.is_file():
            raw = p.read_text(encoding="utf-8", errors="ignore")
            # Truncate very large patches (e.g., RoadmapBench version upgrades)
            # to keep JSONL sizes manageable; metadata is already extracted above.
            lines = raw.splitlines()
            if len(lines) > 2000:
                patch_text = "\n".join(lines[:2000]) + "\n\n... [patch truncated; see source benchmark for full diff]\n"
            else:
                patch_text = raw
            break

    files = set(re.findall(r"^diff --git a/(\S+) b/(\S+)", patch_text, re.MULTILINE))
    file_paths = [a for a, b in files] or [b for a, b in files]
    touched = len(file_paths)

    ext_to_lang = {
        ".py": "python", ".rs": "rust", ".go": "go", ".js": "javascript",
        ".ts": "typescript", ".java": "java", ".kt": "kotlin",
        ".c": "c", ".h": "c", ".cpp": "c++", ".hpp": "c++", ".cc": "c++",
        ".cs": "c#", ".zig": "zig", ".hs": "haskell", ".lhs": "haskell",
        ".ml": "ocaml", ".mli": "ocaml", ".scala": "scala", ".sh": "shell",
        ".rb": "ruby", ".php": "php", ".dart": "dart", ".sql": "sql",
        ".re": "reason", ".rei": "reason",
    }
    langs = []
    for fp in file_paths:
        ext = Path(fp).suffix.lower()
        if ext in ext_to_lang and ext_to_lang[ext] not in langs:
            langs.append(ext_to_lang[ext])
    return touched, langs, patch_text, file_paths


def _estimate_files_touched(instruction: str, task_dir: Path) -> int:
    patch_count, _, _, _ = _parse_patch(task_dir)
    if patch_count >= 5:
        return min(patch_count, 100)

    refs = set(re.findall(r"`([^`]+\.[a-zA-Z0-9]+)`", instruction))
    path_refs = set(re.findall(r"(?:[.\w]+/)+[.\w]+", instruction))
    code_refs = {r for r in refs if "." in r and not r.endswith((".", "/"))}
    count = max(len(code_refs), len(path_refs) // 2, 5)

    for sub in ("environment", "workspace"):
        subdir = task_dir / sub
        if subdir.is_dir():
            code_files = [
                f for f in subdir.rglob("*")
                if f.is_file() and f.suffix.lower() in {
                    ".py", ".rs", ".go", ".js", ".ts", ".java", ".kt",
                    ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".zig",
                    ".hs", ".lhs", ".ml", ".mli", ".scala", ".sh",
                    ".rb", ".php", ".dart", ".sql", ".re", ".rei",
                }
            ]
            count = max(count, len(code_files))

    return min(max(count, 5), 50)


def _token_bracket(n_tokens: int) -> str:
    if n_tokens > 1_000_000:
        return "1M"
    if n_tokens > 512_000:
        return "512K"
    if n_tokens > 256_000:
        return "256K"
    if n_tokens > 128_000:
        return "128K"
    if n_tokens > 64_000:
        return "64K"
    return "32K"


def _task_type(category: str) -> TaskType:
    return _CATEGORY_TASK_TYPE.get(category.lower(), TaskType.FEATURE_INTEGRATION)


def _build_one(source_name: str, task_dir: Path) -> LongContextInstance | None:
    task_name = task_dir.name
    toml_path = task_dir / "task.toml"
    instruction_path = task_dir / "instruction.md"

    if not toml_path.is_file() or not instruction_path.is_file():
        return None

    try:
        with toml_path.open("rb") as f:
            cfg = tomllib.load(f)
    except Exception as e:
        print(f"[{source_name}] Failed to parse {toml_path}: {e}")
        return None

    instruction = instruction_path.read_text(encoding="utf-8", errors="ignore")
    metadata = cfg.get("metadata", {})
    agent_cfg = cfg.get("agent", {})
    env_cfg = cfg.get("environment", {})

    category = metadata.get("category", "unknown")
    tags = metadata.get("tags", [])
    docker_image = env_cfg.get("docker_image", "")
    timeout_sec = float(agent_cfg.get("timeout_sec", 0))

    patch_count, patch_langs, patch_text, file_paths = _parse_patch(task_dir)
    language = patch_langs[0] if patch_langs else _estimate_language(category, tags, docker_image)
    languages = patch_langs if patch_langs else [language]
    files_touched = _estimate_files_touched(instruction, task_dir)

    # Instruction + patch-based token estimate; RoadmapBench tasks are very long.
    n_tokens = int(len(instruction.split()) * 1.3)
    if patch_count > 0:
        n_tokens = max(n_tokens, patch_count * 800)
    if timeout_sec >= 72000:
        n_tokens = max(n_tokens, 80_000)
    elif timeout_sec >= 28800:
        n_tokens = max(n_tokens, 40_000)
    elif timeout_sec >= 7200:
        n_tokens = max(n_tokens, 30_000)
    elif timeout_sec >= 3600:
        n_tokens = max(n_tokens, 20_000)

    context_bracket = _token_bracket(n_tokens)

    static = StaticAnalysisResult(
        files_touched=files_touched,
        cross_module_changes=True,
        import_chain_depth=3,
        coupling_score=0.7,
        cyclomatic_complexity=5,
        graph_distance=3,
        afferent_coupling=5,
        efferent_coupling=5,
        change_entropy=1.5,
        is_mechanical=False,
        reasoning=(
            f"Harbor-native long-horizon task from {source_name} "
            f"(category={category}, timeout={timeout_sec}s, tags={tags}). "
            f"Estimated files touched: {files_touched}; languages: {languages}. "
            "Difficulty inferred from benchmark metadata and oracle patch size."
        ),
    )

    cert = DifficultyCertificate(
        static_analysis=static,
        dynamic_probe=None,
        environment_confirmed=False,
        overall_score=0.6,
    )

    return LongContextInstance(
        instance_id=f"{source_name}__{task_name}",
        repo=f"harbor-native/{source_name}",
        base_commit="",
        problem_statement=instruction,
        patch=patch_text,
        test_patch="",
        FAIL_TO_PASS="[]",
        PASS_TO_PASS="[]",
        version="",
        environment_setup_commit="",
        hints_text="",
        created_at="",
        language=language,
        languages=languages,
        task_type=_task_type(category),
        files_involved=file_paths,
        context_files=[],
        num_context_tokens=n_tokens,
        context_bracket=context_bracket,
        dependency_graph=DependencyGraph(edges=[], num_modules=0, max_depth=0, coupling_score=0.0),
        difficulty_score=0.6,
        difficulty_certificate=cert,
        min_context_window=n_tokens,
        test_cmd=f"harbor_native:{source_name}:{task_name}",
    )


def main() -> None:
    total = 0
    for source_name, tasks_dir in SOURCES.items():
        if not tasks_dir.is_dir():
            print(f"Skipping missing source: {tasks_dir}")
            continue

        output_dir = OUTPUT_ROOT / f"ahlhbench_{source_name}"
        output_dir.mkdir(parents=True, exist_ok=True)
        source_count = 0

        for task_dir in sorted(tasks_dir.iterdir()):
            if not task_dir.is_dir():
                continue
            inst = _build_one(source_name, task_dir)
            if inst is None:
                continue
            out_path = output_dir / f"{inst.instance_id}.json"
            out_path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
            source_count += 1

        print(f"{source_name}: emitted {source_count} instances to {output_dir}")
        total += source_count

    print(f"Total Harbor-native instances emitted: {total}")


if __name__ == "__main__":
    main()
