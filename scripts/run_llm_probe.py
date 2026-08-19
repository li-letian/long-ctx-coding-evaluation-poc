"""Partial-context LLM probe for ahlhbench tasks.

Uses OpenRouter (or any OpenAI-compatible endpoint) to test whether a task can
be solved with only a partial subset of the repository context.  If a strong
model cannot even identify the right files to edit from limited context, that
is evidence the task requires broader long-context reasoning.

Requires OPENROUTER_API_KEY (or OPENAI_API_KEY) in the environment.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

# We use httpx for a light dependency footprint; it is already required by the
# curator module.
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from schema.instance import LongContextInstance

DEFAULT_MODEL = "openrouter/owl-alpha"
API_BASE = "https://openrouter.ai/api/v1"


def _env_api_key() -> str | None:
    return os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")


def _model_id(model: str) -> str:
    """Ensure the model identifier is in OpenRouter format."""
    if "/" in model or model.startswith("openrouter/"):
        return model
    return f"openrouter/{model}"


def _select_partial_context(inst: LongContextInstance, rng: random.Random) -> list[str]:
    """Pick 1-2 files that are NOT part of the gold patch.

    The probe is meaningful only if the model does not see the files that
    actually need to change.
    """
    patch_files = set(inst.files_involved)
    candidates = [f for f in inst.context_files if f not in patch_files]

    # Prefer files close to the patch in the dependency graph (neighbors)
    if inst.dependency_graph and inst.dependency_graph.edges:
        neighbor_scores: dict[str, int] = {}
        for edge in inst.dependency_graph.edges:
            if edge.source in patch_files and edge.target not in patch_files:
                neighbor_scores[edge.target] = neighbor_scores.get(edge.target, 0) + 1
            if edge.target in patch_files and edge.source not in patch_files:
                neighbor_scores[edge.source] = neighbor_scores.get(edge.source, 0) + 1
        ranked = sorted(neighbor_scores.keys(), key=lambda k: -neighbor_scores[k])
        candidates = ranked + [f for f in candidates if f not in neighbor_scores]

    if not candidates:
        # Last resort: include a test file (without its patch content)
        test_files = files_from_patch(inst.test_patch)
        candidates = [f for f in test_files if f not in patch_files]

    if not candidates:
        return []

    count = min(2, len(candidates))
    return rng.sample(candidates, count)


def files_from_patch(patch: str) -> list[str]:
    return re.findall(r"^diff --git a/(.*?) b/", patch, re.MULTILINE)


def _read_file_from_repo(repo_dir: Path, commit: str, filename: str) -> str | None:
    """Read a file at a specific commit using git show."""
    import subprocess
    try:
        result = subprocess.run(
            ["git", "show", f"{commit}:{filename}"],
            cwd=repo_dir, check=True, timeout=30,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        return result.stdout.decode("utf-8", errors="replace")
    except Exception:
        return None


def _build_prompt(
    inst: LongContextInstance,
    context_files: list[str],
    repo_dir: Path | None,
) -> str:
    parts = [
        "You are an expert software engineer. Below is a GitHub issue and a small ",
        "subset of files from the repository. Your task is to figure out which files ",
        "need to be modified to resolve the issue, and briefly explain why.\n",
        "Do NOT write a full patch. Only list the file paths you would edit and a ",
        "one-sentence explanation per file.\n",
        "If you cannot determine the necessary files from the given context, say so.\n\n",
        "=== ISSUE ===\n",
        inst.problem_statement,
        "\n\n",
    ]

    for filename in context_files:
        content = ""
        if repo_dir:
            content = _read_file_from_repo(repo_dir, inst.base_commit, filename) or ""
        if not content:
            content = "(file content not available)"
        # Cap individual file context to avoid blowing up prompt size
        if len(content) > 8_000:
            content = content[:8_000] + "\n... [truncated]"
        parts.extend([f"=== FILE: {filename} ===\n", content, "\n\n"])

    parts.append("Which files would you modify? Please respond as a JSON object with a single key 'files' containing a list of relative file paths.")
    return "".join(parts)


def _parse_response(text: str | None) -> list[str]:
    """Extract file paths from the model response."""
    files: list[str] = []
    if not text:
        return files

    # Try JSON first
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "files" in data:
            files.extend(str(f) for f in data["files"] if f)
        elif isinstance(data, list):
            files.extend(str(f) for f in data if f)
    except Exception:
        pass

    # Fallback: look for quoted or code-blocked paths
    if not files and isinstance(text, str):
        # Matches strings like `path/to/file.py` or 'path/to/file.py' or "path/to/file.py"
        for m in re.finditer(r"['\"`]([a-zA-Z0-9_./\-]+\.(?:py|js|ts|jsx|tsx|rs|go|java|cpp|c|h|hpp|kt|cs|php|rb|swift|dart|hs|ex|exs|ml|erl|clj))['\"`]", text):
            files.append(m.group(1))
        # Matches paths appearing after bullets or "- "
        for m in re.finditer(r"(?:^|\n)\s*[-*]\s*([a-zA-Z0-9_./\-]+\.(?:py|js|ts|jsx|tsx|rs|go|java|cpp|c|h|hpp|kt|cs|php|rb|swift|dart|hs|ex|exs|ml|erl|clj))", text):
            files.append(m.group(1))

    return list(dict.fromkeys(files))  # preserve order, remove dups


def _score_probe(inst: LongContextInstance, predicted_files: list[str]) -> dict[str, Any]:
    """Score a single probe attempt."""
    patch_files = set(inst.files_involved)
    predicted_set = set(predicted_files)

    hits = patch_files & predicted_set
    # Also accept fuzzy matches where the basename matches
    patch_basenames = {Path(p).name for p in patch_files}
    fuzzy_hits = {p for p in predicted_files if Path(p).name in patch_basenames}

    return {
        "exact_hits": sorted(hits),
        "fuzzy_hits": sorted(fuzzy_hits - hits),
        "predicted_files": predicted_files,
        "gold_files": sorted(patch_files),
        "solved": len(hits) > 0 or (len(fuzzy_hits) > 0 and len(patch_files) == 1),
    }


class RateLimitError(Exception):
    """Raised when the API returns 429 Too Many Requests."""

    def __init__(self, message: str, retry_after: int = 30):
        super().__init__(message)
        self.retry_after = retry_after


def _call_model(api_key: str, model: str, prompt: str, temperature: float = 0.2) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Title": "ahlhbench-llm-probe",
    }
    payload = {
        "model": _model_id(model),
        "messages": [
            {"role": "system", "content": "You are a helpful coding assistant. Respond concisely."},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": 512,
    }

    resp = requests.post(
        f"{API_BASE}/chat/completions",
        headers=headers,
        json=payload,
        timeout=(10, 60),
    )
    if resp.status_code == 429:
        retry_after = 30
        try:
            data = resp.json()
            meta = data.get("error", {}).get("metadata", {})
            raw = meta.get("raw", "")
            # Try to extract retry_after from metadata
            retry_after = meta.get("retry_after_seconds", retry_after)
            # Fall back to Retry-After header
            if isinstance(retry_after, str):
                retry_after = int(retry_after)
        except Exception:
            retry_after = int(resp.headers.get("Retry-After", retry_after) or retry_after)
        raise RateLimitError(f"429 Too Many Requests (retry after {retry_after}s)", retry_after)
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


def _probe_one(
    inst: LongContextInstance,
    model: str,
    api_key: str,
    repo_dir: Path | None,
    rng: random.Random,
    max_retries: int = 5,
) -> dict[str, Any]:
    context_files = _select_partial_context(inst, rng)
    prompt = _build_prompt(inst, context_files, repo_dir)

    for attempt in range(max_retries):
        try:
            response = _call_model(api_key, model, prompt)
            predicted = _parse_response(response)
            score = _score_probe(inst, predicted)
            return {
                "context_files": context_files,
                "prompt": prompt,
                "response": response,
                "predicted_files": predicted,
                **score,
                "error": None,
            }
        except RateLimitError as e:
            wait = e.retry_after + 5
            print(f"  rate limit on attempt {attempt + 1}, sleeping {wait}s...", flush=True)
            time.sleep(wait)
        except Exception as e:
            if attempt == max_retries - 1:
                return {
                    "context_files": context_files,
                    "prompt": prompt,
                    "response": "",
                    "predicted_files": [],
                    "exact_hits": [],
                    "fuzzy_hits": [],
                    "gold_files": sorted(inst.files_involved),
                    "solved": False,
                    "error": str(e),
                }
            time.sleep(2 ** attempt)

    # All attempts hit rate limit
    return {
        "context_files": context_files,
        "prompt": prompt,
        "response": "",
        "predicted_files": [],
        "exact_hits": [],
        "fuzzy_hits": [],
        "gold_files": sorted(inst.files_involved),
        "solved": False,
        "error": "429 Too Many Requests after all retries",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run partial-context LLM probe on ahlhbench tasks.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="OpenRouter model identifier")
    parser.add_argument("--num-probes", type=int, default=3, help="Probes per task")
    parser.add_argument("--output", default="data/llm_probe_results.json", help="Output JSON path")
    parser.add_argument("--limit", type=int, default=0, help="Limit number of tasks (0 = all)")
    parser.add_argument("--offset", type=int, default=0, help="Skip first N tasks")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()

    api_key = _env_api_key()
    if not api_key:
        print("Error: OPENROUTER_API_KEY or OPENAI_API_KEY environment variable required.", file=sys.stderr)
        sys.exit(1)

    ahlhbench_dir = Path(__file__).resolve().parent.parent / "data" / "ahlhbench"
    instance_paths = sorted(ahlhbench_dir.glob("*.json"))
    if args.offset > 0:
        instance_paths = instance_paths[args.offset:]
    if args.limit > 0:
        instance_paths = instance_paths[:args.limit]

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Resume from existing partial results
    results: list[dict[str, Any]] = []
    done_ids: set[str] = set()
    if output_path.exists():
        try:
            results = json.loads(output_path.read_text())
            done_ids = {r["instance_id"] for r in results}
            print(f"Resumed from {len(results)} existing results", flush=True)
        except Exception:
            pass

    rng = random.Random(args.seed + args.offset)

    for idx, path in enumerate(instance_paths, 1):
        inst = LongContextInstance.model_validate_json(path.read_text())
        if inst.instance_id in done_ids:
            print(f"[{idx}/{len(instance_paths)}] {inst.instance_id}: skip (already probed)", flush=True)
            continue

        print(f"[{idx}/{len(instance_paths)}] Probing {inst.instance_id}...", flush=True)

        repo_dir: Path | None = None
        if "/" in inst.repo:
            owner, name = inst.repo.split("/", 1)
            repo_dir = Path(__file__).resolve().parent.parent / "scratch" / "clones" / f"{owner}__{name}"
            if not repo_dir.exists():
                repo_dir = None

        probes = []
        for pidx in range(args.num_probes):
            probe_result = _probe_one(inst, args.model, api_key, repo_dir, rng)
            probes.append(probe_result)
            if probe_result["error"]:
                print(f"  probe {pidx+1} error: {probe_result['error']}", flush=True)
            else:
                print(f"  probe {pidx+1}: hits={len(probe_result['exact_hits'])}, solved={probe_result['solved']}", flush=True)

        solved_count = sum(1 for p in probes if p["solved"])
        record = {
            "instance_id": inst.instance_id,
            "repo": inst.repo,
            "num_probes": args.num_probes,
            "solved_count": solved_count,
            "hard": solved_count < (args.num_probes / 2),
            "probes": probes,
        }
        results.append(record)
        done_ids.add(inst.instance_id)

        # Save incrementally so partial progress survives timeouts
        output_path.write_text(json.dumps(results, indent=2) + "\n")

        # Be gentle with free-tier rate limits
        time.sleep(5)

    print(f"\nWrote {len(results)} results to {output_path}", flush=True)


if __name__ == "__main__":
    main()
