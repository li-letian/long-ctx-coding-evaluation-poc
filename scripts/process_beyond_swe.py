"""Process BeyondSWE Harbor-native benchmark into AHLHBench instances.

BeyondSWE ships as a Harbor-format dataset (AweAI-Team/BeyondSWE-harbor) where
each instance is a directory containing `task.toml`, `instruction.md`,
`tests/instance.json`, `tests/test_config.json`, and `solution/solve.sh`.

This adapter reads the Harbor metadata and the instance JSON (which contains the
gold patch, fail-to-pass patch, and test lists) and emits
`LongContextInstance` records without requiring a full clone of all 246
underlying repositories. Static-complexity fields are estimated from the patch
size, file count, and directory span.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tomllib
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import (
    LongContextInstance,
    DifficultyCertificate,
    StaticAnalysisResult,
    DependencyGraph,
    TaskType,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = Path(
    os.environ.get(
        "BEYONDSWE_HARBOR_ROOT",
        str(PROJECT_ROOT / "data" / "sources" / "beyondswe_harbor" / "beyondswe"),
    )
)
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "ahlhbench_beyond_swe"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_EXT_TO_LANG = {
    ".py": "python",
    ".pyi": "python",
    ".rs": "rust",
    ".go": "go",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cpp": "c++",
    ".hpp": "c++",
    ".cc": "c++",
    ".cs": "c#",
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
    ".re": "reason",
    ".rei": "reason",
    ".swift": "swift",
}

_TASK_TYPE_MAP = {
    "debugging": TaskType.BUG_FIX,
    "bugfix": TaskType.BUG_FIX,
    "bug_fix": TaskType.BUG_FIX,
    "depmigrate": TaskType.ARCHITECTURE_CHANGE,
    "domainfix": TaskType.CROSS_COMPONENT_DEBUG,
    "crossrepo": TaskType.CROSS_COMPONENT_DEBUG,
    "doc2repo": TaskType.FEATURE_INTEGRATION,
}


def _files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def _patch_stats_per_file(patch: str) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {}
    current_file: str | None = None
    for line in patch.splitlines():
        m = re.match(r"^diff --git a/(.*?) b/\1", line)
        if m:
            current_file = m.group(1)
            stats.setdefault(current_file, {"additions": 0, "deletions": 0, "changes": 0})
            continue
        if current_file is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            stats[current_file]["additions"] += 1
            stats[current_file]["changes"] += 1
        elif line.startswith("-") and not line.startswith("---"):
            stats[current_file]["deletions"] += 1
            stats[current_file]["changes"] += 1
    return stats


def _languages_from_paths(paths: list[str], default: str | None = None) -> list[str]:
    langs: list[str] = []
    seen = set()
    if default:
        seen.add(default)
        langs.append(default)
    for p in paths:
        ext = Path(p).suffix.lower()
        lang = _EXT_TO_LANG.get(ext)
        if lang and lang not in seen:
            seen.add(lang)
            langs.append(lang)
    return langs


def _is_doc_or_config(path: str) -> bool:
    lower = path.lower()
    return bool(
        re.search(r"\.(md|txt|rst|adoc|json|yml|yaml|toml|ini|cfg)$", lower)
        or re.search(r"(\.(github|gitignore|editorconfig|license|notice|codeowners))|(^\.)", lower)
    )


def _is_test_file(path: str) -> bool:
    lower = path.lower()
    parts = Path(path).parts
    name = parts[-1] if parts else path
    name_lower = name.lower()
    if any(p.lower() in {"tests", "test", "specs", "spec", "__tests__"} for p in parts):
        return True
    test_patterns = (
        "test_", "_test", "_tests", "tests_",
        ".test.", ".tests.", ".spec.", ".specs.",
        "_spec", "_specs", "_it", "_suite",
    )
    if any(name_lower.startswith(p) or name_lower.endswith(p) for p in test_patterns):
        return True
    if re.search(r"(^|[^a-zA-Z0-9])(Test[A-Z]|.*Test(s)?)\.[a-zA-Z0-9]+$", name):
        return True
    return False


def _change_entropy(stats: dict[str, dict[str, int]]) -> float:
    total = sum(s["changes"] for s in stats.values())
    if total == 0:
        return 0.0
    entropy = 0.0
    for s in stats.values():
        changes = s["changes"]
        if changes > 0:
            p = changes / total
            entropy -= p * math.log2(p)
    return entropy


def _estimate_graph_distance(stats: dict[str, dict[str, int]]) -> int:
    code_files = [f for f in stats if not _is_doc_or_config(f) and not _is_test_file(f)]
    if not code_files:
        code_files = [f for f in stats if not _is_doc_or_config(f)]
    if not code_files:
        return -1

    files_touched = len(code_files)
    dirs = {f.rsplit("/", 1)[0] if "/" in f else "." for f in code_files}
    if files_touched >= 5 and len(dirs) >= 2:
        return 3
    if files_touched >= 3:
        return 2
    return 1


def _estimate_coupling(stats: dict[str, dict[str, int]]) -> tuple[int, int, float]:
    code_files = [f for f in stats if not _is_doc_or_config(f) and not _is_test_file(f)]
    if not code_files:
        code_files = list(stats.keys())
    n = len(code_files)
    if n >= 10:
        afferent = n * 2
        efferent = n
    elif n >= 5:
        afferent = n
        efferent = max(1, n // 2)
    elif n >= 1:
        afferent = n
        efferent = max(0, n - 1)
    else:
        afferent = 0
        efferent = 0
    coupling_score = min(1.0, (afferent + efferent) / 20.0)
    return afferent, efferent, coupling_score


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


def _estimate_tokens(instruction: str, patch: str, test_patch: str) -> int:
    # Byte-level approximation: ~4 bytes per token for code/text.
    text = instruction + patch + test_patch
    n_tokens = int(len(text.encode("utf-8", errors="ignore")) / 4.0)
    # Floor based on instruction word count to avoid undercounting terse prompts.
    n_tokens = max(n_tokens, int(len(instruction.split()) * 1.3))
    return n_tokens


def _fallback_files_touched(instruction: str) -> int:
    """Estimate files touched when no gold patch is available."""
    refs = set(re.findall(r"`([^`]+\.[a-zA-Z0-9]+)`", instruction))
    path_refs = set(re.findall(r"(?:[.\w]+/)+[.\w]+", instruction))
    code_refs = {r for r in refs if "." in r and not r.endswith((".", "/"))}
    return min(max(5, len(code_refs), len(path_refs) // 2), 50)


def _normalize_test_list(value: str | list[str] | None) -> str:
    if value is None:
        return "[]"
    if isinstance(value, list):
        return json.dumps(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return json.dumps(parsed)
        except Exception:
            pass
        # If the string is not valid JSON, try to parse Python literal forms.
        try:
            import ast
            parsed = ast.literal_eval(value)
            if isinstance(parsed, list):
                return json.dumps(parsed)
        except Exception:
            pass
    return "[]"


def _repo_from_instance(instance: dict) -> str:
    user = instance.get("user", "")
    repo = instance.get("repo", "")
    if user and repo:
        return f"{user}/{repo}"
    github = instance.get("github", "")
    if github:
        parsed = urlparse(github)
        path = parsed.path.strip("/")
        if path.count("/") >= 2:
            path = "/".join(path.split("/")[:2])
        return path
    return "unknown/unknown"


def _task_type(task_type_str: str | None, category: str | None, tags: list[str]) -> TaskType:
    # Tags carry the BeyondSWE task family (depmigrate, crossrepo, doc2repo, ...);
    # category is generic "debugging" for most tasks, so check tags first.
    for key in [task_type_str] + tags + [category]:
        if not key:
            continue
        mapped = _TASK_TYPE_MAP.get(str(key).lower().strip())
        if mapped:
            return mapped
    return TaskType.BUG_FIX


def composite_score(static: dict) -> int:
    """AHLHBench composite difficulty score used across processors."""
    s = 0
    gd = static.get("graph_distance", -1)
    if gd >= 3:
        s += 3
    elif gd >= 2:
        s += 2
    entropy = static.get("change_entropy", 0.0)
    if entropy > 1.0:
        s += 2
    elif entropy > 0.5:
        s += 1
    c = static.get("afferent_coupling", 0) + static.get("efferent_coupling", 0)
    if c >= 10:
        s += 3
    elif c >= 3:
        s += 2
    if static.get("files_touched", 0) >= 5:
        s += 1
    tokens = static.get("num_context_tokens", 0)
    if tokens > 128_000:
        s += 3
    elif tokens > 64_000:
        s += 2
    elif tokens > 32_000:
        s += 1
    return s


def _build_one(task_dir: Path) -> LongContextInstance | None:
    task_name = task_dir.name
    toml_path = task_dir / "task.toml"
    instruction_path = task_dir / "instruction.md"
    instance_path = task_dir / "tests" / "instance.json"
    test_config_path = task_dir / "tests" / "test_config.json"
    test_sh_path = task_dir / "tests" / "test.sh"

    if not instruction_path.is_file() or not instance_path.is_file():
        return None

    try:
        with instance_path.open("r", encoding="utf-8", errors="ignore") as f:
            instance = json.load(f)
    except Exception as e:
        print(f"[beyongswe] Failed to parse {instance_path}: {e}")
        return None

    instruction = instruction_path.read_text(encoding="utf-8", errors="ignore")

    cfg: dict = {}
    if toml_path.is_file():
        try:
            with toml_path.open("rb") as f:
                cfg = tomllib.load(f)
        except Exception as e:
            print(f"[beyongswe] Failed to parse {toml_path}: {e}")

    test_cfg: dict = {}
    if test_config_path.is_file():
        try:
            with test_config_path.open("r", encoding="utf-8", errors="ignore") as f:
                test_cfg = json.load(f)
        except Exception:
            pass

    metadata = cfg.get("metadata", {})
    agent_cfg = cfg.get("agent", {})
    task_type_str = test_cfg.get("task_type")
    category = metadata.get("category", "")
    tags = metadata.get("tags", [])

    repo = _repo_from_instance(instance)
    base_commit = instance.get("parent_commit", "")
    fixed_commit = instance.get("commit_id", "")
    problem_statement = instance.get("problem_statement") or instruction
    gold_patch = instance.get("patch", "")
    test_patch = instance.get("f2p_patch", "")
    fail_to_pass = _normalize_test_list(instance.get("FAIL_TO_PASS"))
    pass_to_pass = _normalize_test_list(instance.get("PASS_TO_PASS"))

    # Fallback test lists from test_config.json if instance.json lacks them.
    if fail_to_pass == "[]" and test_cfg.get("fail_to_pass"):
        fail_to_pass = _normalize_test_list(test_cfg["fail_to_pass"])
    if pass_to_pass == "[]" and test_cfg.get("pass_to_pass"):
        pass_to_pass = _normalize_test_list(test_cfg["pass_to_pass"])

    # Patch-derived metrics (with fallbacks for doc2repo-style instances that
    # ship a generation task instead of a gold patch).
    gold_stats = _patch_stats_per_file(gold_patch)
    all_patch_files = _files_from_patch(gold_patch)
    code_files = [f for f in all_patch_files if not _is_doc_or_config(f) and not _is_test_file(f)]
    files_touched = len(code_files) if code_files else len(all_patch_files)

    n_tokens = _estimate_tokens(instruction, gold_patch, test_patch)

    if files_touched == 0:
        files_touched = _fallback_files_touched(instruction)
        # Keep an empty files_involved list, but give static metrics a reasonable
        # long-horizon signal based on the instruction scope.
        all_patch_files = []
        code_files = []

    language = (instance.get("language") or "unknown").lower()
    languages = _languages_from_paths(all_patch_files, default=language)
    if not languages and language != "unknown":
        languages = [language]
    primary_lang = languages[0] if languages else language or "unknown"

    entropy = _change_entropy(gold_stats)
    if entropy == 0.0 and files_touched >= 5:
        entropy = 1.5  # conservative entropy for multi-file generation tasks

    graph_distance = _estimate_graph_distance(gold_stats)
    if graph_distance == -1:
        graph_distance = 3 if files_touched >= 5 else 2 if files_touched >= 3 else 1

    afferent, efferent, coupling_score = _estimate_coupling(gold_stats)
    if afferent == 0 and efferent == 0:
        afferent = max(3, files_touched)
        efferent = max(2, files_touched // 2)
        coupling_score = min(1.0, (afferent + efferent) / 20.0)

    context_bracket = _token_bracket(n_tokens)

    # Heuristic cyclomatic complexity from patch size.
    total_changes = sum(s["changes"] for s in gold_stats.values())
    cyclomatic = min(50, max(1, 5 + total_changes // 200))
    if total_changes == 0:
        cyclomatic = min(50, max(5, files_touched))

    cross_module = len({f.rsplit("/", 1)[0] if "/" in f else "." for f in code_files}) >= 2
    if not all_patch_files and files_touched >= 5:
        cross_module = True

    reasoning_parts = [
        f"BeyondSWE Harbor-native task (task_type={task_type_str or category}, tags={tags})",
        f"Files touched: {files_touched}; languages: {languages}",
        f"Graph distance estimate: {graph_distance}; change entropy: {entropy:.2f}",
        f"Coupling estimate (Ca={afferent}, Ce={efferent})",
    ]

    static = StaticAnalysisResult(
        files_touched=files_touched,
        cross_module_changes=cross_module,
        import_chain_depth=3 if files_touched >= 5 else 2,
        coupling_score=coupling_score,
        cyclomatic_complexity=cyclomatic,
        graph_distance=graph_distance,
        afferent_coupling=afferent,
        efferent_coupling=efferent,
        change_entropy=entropy,
        is_mechanical=(files_touched <= 1 and total_changes < 10 and n_tokens < 5000),
        reasoning="; ".join(reasoning_parts),
    )

    comp = composite_score({
        "graph_distance": static.graph_distance,
        "change_entropy": static.change_entropy,
        "afferent_coupling": static.afferent_coupling,
        "efferent_coupling": static.efferent_coupling,
        "files_touched": static.files_touched,
        "num_context_tokens": n_tokens,
    })
    overall_score = min(1.0, 0.25 + comp / 18.0)

    cert = DifficultyCertificate(
        static_analysis=static,
        dynamic_probe=None,
        environment_confirmed=False,
        overall_score=overall_score,
    )

    test_cmd = ""
    if test_sh_path.is_file():
        test_cmd = test_sh_path.read_text(encoding="utf-8", errors="ignore").splitlines()[0] if test_sh_path.stat().st_size else ""
    if not test_cmd:
        test_cmd = f"harbor_native:beyondswe:{task_name}"

    return LongContextInstance(
        instance_id=f"beyongswe__{task_name}",
        repo=repo,
        base_commit=base_commit,
        problem_statement=problem_statement,
        patch=gold_patch,
        test_patch=test_patch,
        FAIL_TO_PASS=fail_to_pass,
        PASS_TO_PASS=pass_to_pass,
        version="",
        environment_setup_commit=fixed_commit,
        hints_text="",
        created_at="",
        language=primary_lang,
        languages=languages,
        task_type=_task_type(task_type_str, category, tags),
        files_involved=all_patch_files,
        context_files=all_patch_files,
        num_context_tokens=n_tokens,
        context_bracket=context_bracket,
        dependency_graph=DependencyGraph(edges=[], num_modules=0, max_depth=0, coupling_score=0.0),
        difficulty_score=overall_score,
        difficulty_certificate=cert,
        min_context_window=n_tokens,
        test_cmd=test_cmd,
    )


def main() -> None:
    if not SOURCE_ROOT.is_dir():
        print(f"BeyondSWE source root not found: {SOURCE_ROOT}")
        sys.exit(1)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    instances: list[LongContextInstance] = []
    skipped: list[str] = []

    for task_dir in sorted(SOURCE_ROOT.iterdir()):
        if not task_dir.is_dir():
            continue
        try:
            inst = _build_one(task_dir)
        except Exception as e:
            skipped.append(f"{task_dir.name}: {e}")
            continue
        if inst is None:
            continue

        safe_name = inst.instance_id.replace("/", "__").replace(".", "_")
        out_path = OUTPUT_DIR / f"{safe_name}.json"
        out_path.write_text(inst.model_dump_json(indent=2) + "\n", encoding="utf-8")
        instances.append(inst)
        print(
            f"[beyongswe] {inst.instance_id}: files={inst.difficulty_certificate.static_analysis.files_touched} "
            f"gd={inst.difficulty_certificate.static_analysis.graph_distance} "
            f"entropy={inst.difficulty_certificate.static_analysis.change_entropy:.2f} "
            f"tokens={inst.num_context_tokens}"
        )

    quality = []
    for inst in instances:
        static = inst.difficulty_certificate.static_analysis
        score = composite_score({
            "graph_distance": static.graph_distance,
            "change_entropy": static.change_entropy,
            "afferent_coupling": static.afferent_coupling,
            "efferent_coupling": static.efferent_coupling,
            "files_touched": static.files_touched,
            "num_context_tokens": inst.num_context_tokens,
        })
        if score >= 4:
            quality.append((inst.instance_id, inst.repo, inst.language, score))

    print(f"\nBeyondSWE: emitted {len(instances)} instances to {OUTPUT_DIR}")
    print(f"Quality long tasks (composite score >= 4): {len(quality)} / {len(instances)}")
    if skipped:
        print(f"Skipped {len(skipped)} tasks:")
        for s in skipped[:20]:
            print(f"  {s}")

    by_lang: dict[str, int] = defaultdict(int)
    for inst in instances:
        by_lang[inst.language] += 1

    summary = {
        "dataset_name": "ahlhbench_beyond_swe",
        "source": "https://huggingface.co/datasets/AweAI-Team/BeyondSWE-harbor",
        "total_instances": len(instances),
        "quality_long_tasks": len(quality),
        "by_language": dict(by_lang),
    }
    (OUTPUT_DIR / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
