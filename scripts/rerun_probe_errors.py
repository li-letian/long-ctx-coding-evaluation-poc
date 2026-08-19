"""Rerun LLM probe tasks that previously failed with errors (e.g., 429)."""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from run_llm_probe import _env_api_key, _probe_one
from schema.instance import LongContextInstance

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
AHLHBENCH_DIR = DATA_DIR / "ahlhbench"


def main() -> None:
    parser = argparse.ArgumentParser(description="Rerun LLM probe tasks that previously failed.")
    parser.add_argument("--model", default="openrouter/free", help="OpenRouter model identifier")
    parser.add_argument("--sleep", type=float, default=5.0, help="Seconds to sleep between requests")
    parser.add_argument("--num-probes", type=int, default=1, help="Probes per task")
    parser.add_argument("--offset", type=int, default=0, help="Skip first N error tasks")
    parser.add_argument("--limit", type=int, default=0, help="Process only N error tasks (0 = all)")
    args = parser.parse_args()

    api_key = _env_api_key()
    if not api_key:
        print("Error: OPENROUTER_API_KEY or OPENAI_API_KEY required.", file=sys.stderr)
        sys.exit(1)

    output_path = DATA_DIR / "llm_probe_results.json"
    results = json.loads(output_path.read_text())
    results_by_id = {r["instance_id"]: r for r in results}

    error_ids = [
        r["instance_id"]
        for r in results
        if any(p.get("error") for p in r.get("probes", []))
    ]
    if args.offset > 0:
        error_ids = error_ids[args.offset:]
    if args.limit > 0:
        error_ids = error_ids[:args.limit]
    print(f"Found {len(error_ids)} tasks with probe errors to rerun", flush=True)

    rng = random.Random(42)
    model = args.model
    num_probes = args.num_probes

    for idx, inst_id in enumerate(error_ids, 1):
        path = AHLHBENCH_DIR / f"{inst_id}.json"
        inst = LongContextInstance.model_validate_json(path.read_text())

        repo_dir: Path | None = None
        if "/" in inst.repo:
            owner, name = inst.repo.split("/", 1)
            repo_dir = Path(__file__).resolve().parent.parent / "scratch" / "clones" / f"{owner}__{name}"
            if not repo_dir.exists():
                repo_dir = None

        print(f"[{idx}/{len(error_ids)}] Rerunning {inst_id}...", flush=True)

        # Sleep to avoid 429 (free tier is strict)
        time.sleep(args.sleep)

        probes = []
        for pidx in range(num_probes):
            probe_result = _probe_one(inst, model, api_key, repo_dir, rng, max_retries=5)
            probes.append(probe_result)
            if probe_result["error"]:
                print(f"  probe {pidx+1} still error: {probe_result['error']}", flush=True)
            else:
                print(f"  probe {pidx+1}: hits={len(probe_result['exact_hits'])}, solved={probe_result['solved']}", flush=True)

        solved_count = sum(1 for p in probes if p["solved"])
        record = {
            "instance_id": inst.instance_id,
            "repo": inst.repo,
            "num_probes": num_probes,
            "solved_count": solved_count,
            "hard": solved_count < (num_probes / 2),
            "probes": probes,
        }
        results_by_id[inst_id] = record

        # Save after each task
        output_path.write_text(json.dumps(list(results_by_id.values()), indent=2) + "\n")

    print(f"\nRerun complete. Results saved to {output_path}", flush=True)


if __name__ == "__main__":
    main()
