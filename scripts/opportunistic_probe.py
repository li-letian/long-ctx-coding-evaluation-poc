"""Opportunistic partial-context LLM probe using OpenRouter free models.

Scans all data/ahlhbench_*/ directories, picks tasks that have not yet been
probed, and runs a small batch through the strongest currently free OpenRouter
model. Designed to be called from cron every ~15 minutes so it can catch quota
refreshes without manual babysitting.

Requires OPENROUTER_API_KEY in the environment.
"""

from __future__ import annotations

import atexit
import fcntl
import json
import os
import random
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from schema.instance import LongContextInstance
from scripts.run_llm_probe import _probe_one, _env_api_key, _call_model, _model_id


def _acquire_lock() -> bool:
    """Acquire a PID file lock so multiple cron/manual runs do not clobber output."""
    lock_path = Path("/tmp/ahlhbench_opportunistic_probe.lock")
    lock_file = open(lock_path, "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_file.close()
        return False
    lock_file.write(str(os.getpid()) + "\n")
    lock_file.flush()
    atexit.register(lambda: (fcntl.flock(lock_file, fcntl.LOCK_UN), lock_file.close()))
    return True


if not _acquire_lock():
    print("Another opportunistic probe is already running; exiting.", flush=True)
    sys.exit(0)

# Free model candidates, in order of preferred strength. The script picks the
# first one that answers a tiny health-check prompt without provider errors.
# Refreshed from OpenRouter /models list (2026-08): prefer 1M-context Nemotron
# variants and strong coding-specialized free models, fall back to Gemma / GPT-OSS.
CANDIDATE_MODELS = [
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3.5-lightning:free",
    "poolside/laguna-s-2.1:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
    "cohere/north-mini-code:free",
    "google/gemma-4-31b-it:free",
    "openai/gpt-oss-20b:free",
]
OUTPUT_NAME = "llm_probe_results_opportunistic.json"
# Allow manual bursts via environment variable; cron runs use a conservative default.
BATCH_SIZE = int(os.environ.get("OPPORTUNISTIC_PROBE_BATCH_SIZE", "2"))
NUM_PROBES = 3
MAX_RETRIES = 2
SEED = 42
# Optional: restrict probing to a curated target list (JSON with "instance_ids").
PROBE_TARGET_FILE = os.environ.get("PROBE_TARGET_FILE", "")
# Optional: only use the strongest model; if it is unavailable, exit instead of
# falling back to a weaker yardstick (keeps the probe certificate uniform).
PROBE_UNIFORM_ONLY = os.environ.get("PROBE_UNIFORM_ONLY", "") == "1"
# Optional: also probe harbor-native tasks (normally skipped). With no repo
# context available, the probe degrades to an instruction-only attempt — which
# is itself a difficulty signal: a strong model that cannot solve the task from
# the instruction alone shows the task needs the full environment and
# multi-step execution (i.e., is long-horizon by construction).
PROBE_ALLOW_HARBOR_NATIVE = os.environ.get("PROBE_ALLOW_HARBOR_NATIVE", "") == "1"


def _load_existing(output_path: Path) -> tuple[list[dict[str, Any]], set[str]]:
    if not output_path.exists():
        return [], set()
    try:
        results = json.loads(output_path.read_text())
        done = {r["instance_id"] for r in results}
        return results, done
    except Exception:
        return [], set()


def _load_candidate_index(root: Path, done_ids: set[str]) -> tuple[list[Path], int] | None:
    """Load the lightweight probe candidate index if it exists."""
    if PROBE_ALLOW_HARBOR_NATIVE:
        # The prebuilt index excludes harbor-native tasks; bypass it.
        return None
    index_path = root / "probe_candidate_index.json"
    if not index_path.exists():
        return None
    try:
        data = json.loads(index_path.read_text())
    except Exception:
        return None
    paths: list[Path] = []
    skipped = 0
    for entry in data.get("entries", []):
        iid = entry.get("instance_id")
        if not iid or iid in done_ids:
            continue
        test_cmd = entry.get("test_cmd") or ""
        if test_cmd.startswith("harbor_native:"):
            skipped += 1
            continue
        paths.append(root.parent / entry["path"])
    return paths, skipped


def _find_candidate_instances(root: Path, done_ids: set[str]) -> tuple[list[Path], int]:
    """Find all per-instance JSON files under data/ahlhbench_*/.

    Uses raw JSON parsing instead of Pydantic validation for speed; some
    instance files are very large and full validation of every candidate is
    prohibitively slow.
    """
    cached = _load_candidate_index(root, done_ids)
    if cached is not None:
        return cached

    paths: list[Path] = []
    skipped = 0
    for subdir in sorted(root.glob("ahlhbench_*")):
        if not subdir.is_dir():
            continue
        for p in sorted(subdir.rglob("*.json")):
            # Skip aggregate summaries and other metadata files
            if p.name.endswith("_summary.json") or p.name == "summary.json":
                continue
            try:
                raw = json.loads(p.read_text())
            except Exception:
                skipped += 1
                continue
            iid = raw.get("instance_id")
            if not iid or iid in done_ids:
                continue
            # Skip harbor-native tasks: they are already long-horizon by design
            # and do not have a patch/repo context suitable for the partial-context
            # probe used on SWE-bench-style instances — unless explicitly allowed.
            test_cmd = raw.get("test_cmd") or ""
            if test_cmd.startswith("harbor_native:") and not PROBE_ALLOW_HARBOR_NATIVE:
                skipped += 1
                continue
            paths.append(p)
    return paths, skipped


def _repo_dir(inst: LongContextInstance, root: Path) -> Path | None:
    if "/" not in inst.repo:
        return None
    owner, name = inst.repo.split("/", 1)
    repo_dir = root / "scratch" / "clones" / f"{owner}__{name}"
    return repo_dir if repo_dir.exists() else None


def _pick_working_model(api_key: str) -> str | None:
    """Return the first free model that responds to a trivial prompt."""
    candidates = CANDIDATE_MODELS[:1] if PROBE_UNIFORM_ONLY else CANDIDATE_MODELS
    for model in candidates:
        try:
            _call_model(api_key, model, "Respond with the single word OK.", temperature=0.0)
            print(f"Using model {model}", flush=True)
            return model
        except Exception as e:
            msg = str(e).lower()
            print(f"  {model} unavailable: {e}", flush=True)
            if "429" in msg:
                # Rate limit means the model may work later; still try others,
                # but if every model is 429 we should stop rather than burn quota.
                continue
    return None


def main() -> None:
    api_key = _env_api_key()
    if not api_key:
        print("OPENROUTER_API_KEY not set; exiting.", flush=True)
        sys.exit(0)

    root = Path(__file__).resolve().parent.parent
    data_dir = root / "data"
    output_path = data_dir / OUTPUT_NAME
    output_path.parent.mkdir(parents=True, exist_ok=True)

    results, done_ids = _load_existing(output_path)
    print(f"Loaded {len(results)} existing probe results", flush=True)

    model = _pick_working_model(api_key)
    if model is None:
        print("No working free model right now; exiting cleanly for next cron cycle.", flush=True)
        return

    instance_paths, skipped = _find_candidate_instances(data_dir, done_ids)
    print(f"Unprobed candidates: {len(instance_paths)} (skipped {skipped})", flush=True)

    if PROBE_TARGET_FILE:
        target_ids = set(json.loads(Path(PROBE_TARGET_FILE).read_text()).get("instance_ids", []))
        # Instance files are named by instance_id, but some sources sanitize
        # dots to underscores (e.g., FeatureBench), so match both spellings.
        target_stems = target_ids | {i.replace(".", "_") for i in target_ids}
        before = len(instance_paths)
        instance_paths = [p for p in instance_paths if p.stem in target_stems]
        found = {p.stem for p in instance_paths}
        missing = [i for i in target_ids - done_ids
                   if i not in found and i.replace(".", "_") not in found]
        if missing:
            print(f"Warning: {len(missing)} target ids not found as instance files", flush=True)
        print(f"Target-file filter: {before} -> {len(instance_paths)} candidates", flush=True)

    if not instance_paths:
        print("Nothing to probe; exiting.", flush=True)
        return

    # Prioritize quality long tasks (composite score >= 4) so limited free-tier
    # probe budget is spent where it matters most. Shuffle within each tier.
    def _composite_score(path: Path) -> int:
        try:
            raw = json.loads(path.read_text())
            cert = raw.get("difficulty_certificate") or {}
            s = cert.get("static_analysis") or {}
            if not s:
                return 0
            score = 0
            gd = s.get("graph_distance", -1)
            if gd >= 3:
                score += 3
            elif gd >= 2:
                score += 2
            entropy = s.get("change_entropy", 0.0)
            if entropy > 1.0:
                score += 2
            elif entropy > 0.5:
                score += 1
            coupling = s.get("afferent_coupling", 0) + s.get("efferent_coupling", 0)
            if coupling >= 10:
                score += 3
            elif coupling >= 3:
                score += 2
            if s.get("files_touched", 0) >= 5:
                score += 1
            tokens = raw.get("num_context_tokens", 0)
            if tokens > 128_000:
                score += 3
            elif tokens > 64_000:
                score += 2
            elif tokens > 32_000:
                score += 1
            return score
        except Exception:
            return 0

    rng = random.Random(SEED + len(results))

    # Use precomputed composite scores from the index when available to avoid
    # re-reading huge instance files.
    index_path = data_dir / "probe_candidate_index.json"
    precomputed_scores: dict[str, int] = {}
    if index_path.exists():
        try:
            idx = json.loads(index_path.read_text())
            for entry in idx.get("entries", []):
                precomputed_scores[entry["instance_id"]] = entry.get("composite_score", 0)
        except Exception:
            pass

    scored: list[tuple[int, Path]] = []
    for p in instance_paths:
        iid = p.stem
        if iid in precomputed_scores:
            scored.append((precomputed_scores[iid], p))
        else:
            scored.append((_composite_score(p), p))

    # Sort descending by score, then shuffle within each score tier
    scored.sort(key=lambda x: x[0], reverse=True)
    tiers: dict[int, list[Path]] = {}
    for score, path in scored:
        tiers.setdefault(score, []).append(path)
    shuffled_todo: list[Path] = []
    for score in sorted(tiers.keys(), reverse=True):
        tier = tiers[score]
        rng.shuffle(tier)
        shuffled_todo.extend(tier)
    batch = shuffled_todo[:BATCH_SIZE]

    hit_rate_limit = False
    for path in batch:
        inst = LongContextInstance.model_validate_json(path.read_text())
        print(f"Probing {inst.instance_id} with {model}...", flush=True)

        repo_dir = _repo_dir(inst, root)
        probes = []
        for pidx in range(NUM_PROBES):
            probe_result = _probe_one(inst, model, api_key, repo_dir, rng, max_retries=MAX_RETRIES)
            probes.append(probe_result)
            err = probe_result.get("error")
            if err:
                print(f"  probe {pidx + 1} error: {err}", flush=True)
                if "429" in err:
                    hit_rate_limit = True
            else:
                print(f"  probe {pidx + 1}: hits={len(probe_result['exact_hits'])}, solved={probe_result['solved']}", flush=True)

        solved_count = sum(1 for p in probes if p["solved"])
        record = {
            "instance_id": inst.instance_id,
            "repo": inst.repo,
            "model": model,
            "num_probes": NUM_PROBES,
            "solved_count": solved_count,
            "hard": solved_count < (NUM_PROBES / 2),
            "probes": probes,
        }
        results.append(record)
        done_ids.add(inst.instance_id)
        output_path.write_text(json.dumps(results, indent=2) + "\n")

        if hit_rate_limit:
            print("Rate limit hit; stopping batch early.", flush=True)
            break

        # Be gentle with free-tier limits; 2s is enough for the 1M-context free models.
        time.sleep(2)

    print(f"Total probe results now: {len(results)}", flush=True)


if __name__ == "__main__":
    main()
