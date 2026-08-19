"""Process LongCLI-Bench into AHLHBench instances.

LongCLI-Bench is a terminal-agent benchmark with 20 long-horizon CLI tasks
(extending Terminal-Bench). Each task provides:

* ``task.yaml`` — metadata (category, tags, timeouts, F2P/P2P parser modes)
* ``INSTRUCTION.md`` — the full problem statement
* a codebase subdirectory (e.g. ``cow/``, ``cs61-hog/``)
* ``tests/`` — ``f2p.py`` and ``p2p.py`` test scripts
* ``run-tests.sh`` / ``Dockerfile`` / ``docker-compose.yaml`` harness files

The public repository contains only the *initial* codebase for each task and
empty ``solution.sh`` files, so a true gold patch is not available. This
processor therefore emits Harbor-ish task records with AHLHBench
static-complexity fields inferred from the task metadata and the size/shape of
the initial codebase.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import (
    LongContextInstance,
    DifficultyCertificate,
    StaticAnalysisResult,
    DependencyGraph,
    TaskType,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = Path(os.environ.get(
    "LONGCLI_ROOT",
    PROJECT_ROOT / "data" / "sources" / "longcli-bench" / "tasks_long_cli",
))
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_longcli_bench"

_CODE_EXTENSIONS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".jsx": "javascript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "c++",
    ".hpp": "c++",
    ".cc": "c++",
    ".go": "go",
    ".rs": "rust",
    ".zig": "zig",
    ".hs": "haskell",
    ".lhs": "haskell",
    ".ml": "ocaml",
    ".mli": "ocaml",
    ".scala": "scala",
    ".sh": "shell",
    ".rb": "ruby",
    ".php": "php",
    ".dart": "dart",
    ".sql": "sql",
    ".rkt": "racket",
    ".scm": "scheme",
    ".ss": "scheme",
    ".sml": "sml",
}

# Directories that are typically vendored dependencies, build outputs, or
# bundled frameworks rather than task-authored source code.
_VENDORED_DIR_NAMES = {
    "third_party",
    "thirdparty",
    "libs",
    "lib",
    "node_modules",
    "vendor",
    "vendors",
    "build",
    "build_support",
    "dist",
    "out",
    "target",
    "__pycache__",
    ".git",
    ".github",
    "adapters",
    "resources",
    "static",
    "logo",
}

_TASK_TYPE_MAP = {
    "from_scratch": TaskType.FEATURE_INTEGRATION,
    "feature_add": TaskType.FEATURE_INTEGRATION,
    "bug_fix": TaskType.BUG_FIX,
    "project_refactor": TaskType.REFACTORING,
}

# Tasks whose names strongly indicate a particular category.
_NAME_TYPE_HINTS = {
    "cow": TaskType.FEATURE_INTEGRATION,
    "fs": TaskType.FEATURE_INTEGRATION,
    "lock": TaskType.FEATURE_INTEGRATION,
    "mmap": TaskType.FEATURE_INTEGRATION,
    "net": TaskType.FEATURE_INTEGRATION,
    "pgtbl": TaskType.FEATURE_INTEGRATION,
    "syscall": TaskType.FEATURE_INTEGRATION,
    "thread": TaskType.FEATURE_INTEGRATION,
    "traps": TaskType.FEATURE_INTEGRATION,
    "util": TaskType.FEATURE_INTEGRATION,
    "ants": TaskType.FEATURE_INTEGRATION,
    "cats": TaskType.FEATURE_INTEGRATION,
    "hog": TaskType.FEATURE_INTEGRATION,
    "scheme": TaskType.FEATURE_INTEGRATION,
    "hw08": TaskType.FEATURE_INTEGRATION,
    "hw26": TaskType.FEATURE_INTEGRATION,
    "hw35": TaskType.FEATURE_INTEGRATION,
    "p0": TaskType.FEATURE_INTEGRATION,
    "p1": TaskType.FEATURE_INTEGRATION,
    "p2": TaskType.FEATURE_INTEGRATION,
}


def _is_vendored(path: Path) -> bool:
    """Return True if any component of the path is a vendored/build directory."""
    return any(part in _VENDORED_DIR_NAMES for part in path.parts)


def _parse_copy_dirs(dockerfile: Path) -> list[Path]:
    """Return local source directories copied into the container by Dockerfile."""
    dirs: list[Path] = []
    if not dockerfile.is_file():
        return dirs
    try:
        text = dockerfile.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return dirs
    # Match: COPY <src> [<src> ...] <dest>
    for line in text.splitlines():
        line = line.strip()
        if not line.upper().startswith("COPY "):
            continue
        # Ignore comment lines
        if line.startswith("#"):
            continue
        parts = line[5:].strip().split()
        if len(parts) < 2:
            continue
        # All but the last part are source paths
        for src in parts[:-1]:
            src = src.strip("./")
            if not src or src in {"INSTRUCTION.md", "run-tests.sh", "solution.sh"}:
                continue
            p = dockerfile.parent / src
            if p.is_dir():
                dirs.append(p)
    return dirs


def _code_dirs(task_dir: Path) -> list[Path]:
    """Locate codebase directories under a task directory."""
    copied = _parse_copy_dirs(task_dir / "Dockerfile")
    if copied:
        return copied

    # Fallback: top-level directories that are not tests/ and contain code files.
    candidates = [
        d for d in task_dir.iterdir()
        if d.is_dir() and d.name != "tests"
    ]
    scored: list[tuple[int, Path]] = []
    for d in candidates:
        code_files = [
            f for f in d.rglob("*")
            if f.is_file() and f.suffix.lower() in _CODE_EXTENSIONS
        ]
        scored.append((len(code_files), d))
    scored.sort(reverse=True)
    return [d for _, d in scored[:1]]


def _iter_code_files(code_dirs: list[Path]):
    """Yield non-vendored source files under the given code directories."""
    for d in code_dirs:
        for f in d.rglob("*"):
            if not f.is_file():
                continue
            if f.suffix.lower() not in _CODE_EXTENSIONS:
                continue
            if _is_vendored(f):
                continue
            yield f


def _detect_languages(code_dirs: list[Path]) -> list[str]:
    """Infer programming languages from source file extensions."""
    langs: set[str] = set()
    for f in _iter_code_files(code_dirs):
        lang = _CODE_EXTENSIONS.get(f.suffix.lower())
        if lang:
            langs.add(lang)
    return sorted(langs)


def _estimate_files_touched(code_dirs: list[Path], instruction: str) -> int:
    """Estimate how many files an agent must modify."""
    # Count non-vendored source files in the codebase as an upper-bound proxy.
    code_files = list(_iter_code_files(code_dirs))
    count = len(code_files)

    # Look for explicit file references in the instruction.
    refs = set(re.findall(r"`([^`]+\.[a-zA-Z0-9]+)`", instruction))
    code_refs = {r for r in refs if "." in r and not r.endswith((".", "/"))}
    if code_refs:
        count = max(count, len(code_refs))

    # Clamp to a reasonable estimate for typical long-horizon tasks.
    return min(max(count, 3), 80)


def _count_code_tokens(code_dirs: list[Path]) -> int:
    """Rough token count of non-vendored source files in the codebase."""
    total_words = 0
    for f in _iter_code_files(code_dirs):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        total_words += len(text.split())
    return int(total_words * 1.3)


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


def _task_type(category: str, task_name: str, instruction: str) -> TaskType:
    category = (category or "").lower().strip()
    if category in _TASK_TYPE_MAP:
        return _TASK_TYPE_MAP[category]

    # Infer from task-name stem.
    stem = task_name.lower().split("_")[-1]
    if stem in _NAME_TYPE_HINTS:
        return _NAME_TYPE_HINTS[stem]

    # Infer from instruction keywords.
    inst_lower = instruction.lower()
    if "bug" in inst_lower or "fix" in inst_lower or "debug" in inst_lower:
        return TaskType.BUG_FIX
    if "refactor" in inst_lower or "restructure" in inst_lower:
        return TaskType.REFACTORING
    if "from scratch" in inst_lower or "implement" in inst_lower:
        return TaskType.FEATURE_INTEGRATION
    return TaskType.FEATURE_INTEGRATION


def _build_one(task_dir: Path) -> LongContextInstance | None:
    task_name = task_dir.name
    yaml_path = task_dir / "task.yaml"
    instruction_path = task_dir / "INSTRUCTION.md"

    if not yaml_path.is_file() or not instruction_path.is_file():
        return None

    try:
        with yaml_path.open("r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except Exception as e:
        print(f"[longcli-bench] Failed to parse {yaml_path}: {e}")
        return None

    if not isinstance(cfg, dict):
        return None

    instruction = instruction_path.read_text(encoding="utf-8", errors="ignore")
    category = cfg.get("category", "software-engineering") or "software-engineering"
    tags = cfg.get("tags") or []
    timeout_sec = float(cfg.get("max_agent_timeout_sec", 7200) or 7200)
    parser_f2p = cfg.get("parser_results_f2p", "text") or "text"
    parser_p2p = cfg.get("parser_results_p2p", "pytest") or "pytest"

    code_dirs = _code_dirs(task_dir)
    languages = _detect_languages(code_dirs)
    language = languages[0] if languages else "unknown"

    files_touched = _estimate_files_touched(code_dirs, instruction)

    instruction_tokens = int(len(instruction.split()) * 1.3)
    code_tokens = _count_code_tokens(code_dirs)
    n_tokens = max(instruction_tokens, code_tokens)

    # Long-horizon timeout boost (matches harbor_native heuristic).
    if timeout_sec >= 72000:
        n_tokens = max(n_tokens, 80_000)
    elif timeout_sec >= 28800:
        n_tokens = max(n_tokens, 40_000)
    elif timeout_sec >= 7200:
        n_tokens = max(n_tokens, 30_000)
    elif timeout_sec >= 3600:
        n_tokens = max(n_tokens, 20_000)

    # Use realistic human time estimates as an additional signal of context size.
    expert_min = cfg.get("expert_time_estimate_min")
    junior_min = cfg.get("junior_time_estimate_min")
    meaningful_expert = isinstance(expert_min, (int, float)) and expert_min >= 10
    meaningful_junior = isinstance(junior_min, (int, float)) and junior_min >= 10
    if meaningful_expert and expert_min >= 480:
        n_tokens = max(n_tokens, 80_000)
    elif meaningful_expert and expert_min >= 120:
        n_tokens = max(n_tokens, 50_000)
    elif meaningful_junior and junior_min >= 480:
        n_tokens = max(n_tokens, 60_000)

    context_bracket = _token_bracket(n_tokens)

    # Collect involved file paths relative to the task directory.
    files_involved: list[str] = [
        str(f.relative_to(task_dir)) for f in _iter_code_files(code_dirs)
    ]

    time_note = ""
    if meaningful_expert:
        time_note += f" expert_time={expert_min}min"
    if meaningful_junior:
        time_note += f" junior_time={junior_min}min"

    static = StaticAnalysisResult(
        files_touched=files_touched,
        cross_module_changes=len(code_dirs) > 1 or files_touched > 10,
        import_chain_depth=3,
        coupling_score=0.7,
        cyclomatic_complexity=5,
        graph_distance=3,
        afferent_coupling=5,
        efferent_coupling=5,
        change_entropy=1.5,
        is_mechanical=False,
        reasoning=(
            f"LongCLI-Bench terminal-agent task (category={category}, "
            f"timeout={timeout_sec}s, tags={tags}, parser_f2p={parser_f2p}, "
            f"parser_p2p={parser_p2p}{time_note}). "
            f"Estimated files touched: {files_touched}; languages: {languages}. "
            "Difficulty inferred from long-horizon task metadata and codebase size. "
            "No gold patch is provided in the public repository."
        ),
    )

    cert = DifficultyCertificate(
        static_analysis=static,
        dynamic_probe=None,
        environment_confirmed=False,
        overall_score=0.6,
    )

    return LongContextInstance(
        instance_id=f"longcli-bench__{task_name}",
        repo="finyorko/longcli-bench",
        base_commit="",
        problem_statement=instruction,
        patch="",
        test_patch="",
        FAIL_TO_PASS="[]",
        PASS_TO_PASS="[]",
        version="",
        environment_setup_commit="",
        hints_text="",
        created_at="",
        language=language,
        languages=languages,
        task_type=_task_type(category, task_name, instruction),
        files_involved=files_involved,
        context_files=[],
        num_context_tokens=n_tokens,
        context_bracket=context_bracket,
        dependency_graph=DependencyGraph(edges=[], num_modules=0, max_depth=0, coupling_score=0.0),
        difficulty_score=0.6,
        difficulty_certificate=cert,
        min_context_window=n_tokens,
        test_cmd=f"longcli-bench:{task_name}",
    )


def _is_quality_long_task(inst: LongContextInstance, cfg: dict) -> bool:
    """Heuristic for tasks that are genuinely long-horizon/complex."""
    if inst.num_context_tokens >= 64_000:
        return True
    if inst.difficulty_certificate and inst.difficulty_certificate.static_analysis.files_touched >= 20:
        return True
    expert_min = cfg.get("expert_time_estimate_min")
    junior_min = cfg.get("junior_time_estimate_min")
    if isinstance(expert_min, (int, float)) and expert_min >= 60:
        return True
    if isinstance(junior_min, (int, float)) and junior_min >= 120:
        return True
    return False


def main() -> None:
    if not SOURCE_DIR.is_dir():
        print(f"[longcli-bench] Source directory not found: {SOURCE_DIR}")
        return

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    emitted = 0
    skipped = 0
    quality_ids: list[str] = []

    for task_dir in sorted(SOURCE_DIR.iterdir()):
        if not task_dir.is_dir():
            continue
        inst = _build_one(task_dir)
        if inst is None:
            skipped += 1
            continue
        out_path = OUTPUT_DIR / f"{inst.instance_id}.json"
        out_path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
        emitted += 1

        yaml_path = task_dir / "task.yaml"
        try:
            with yaml_path.open("r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f) or {}
        except Exception:
            cfg = {}
        if _is_quality_long_task(inst, cfg):
            quality_ids.append(inst.instance_id)

    print(f"[longcli-bench] Emitted {emitted} instances to {OUTPUT_DIR}")
    print(f"[longcli-bench] Quality long tasks: {len(quality_ids)}")
    for qid in quality_ids:
        print(f"  - {qid}")
    if skipped:
        print(f"[longcli-bench] Skipped {skipped} directories")


if __name__ == "__main__":
    main()
