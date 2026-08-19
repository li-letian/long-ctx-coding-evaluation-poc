"""Generate the JSON payload embedded in docs/midterm_dashboard.html."""

from __future__ import annotations

import json
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    ahlhbench_dir = root / "data" / "ahlhbench"
    probe_path = root / "data" / "llm_probe_results.json"

    probe_map: dict[str, dict] = {}
    if probe_path.exists():
        for rec in json.loads(probe_path.read_text()):
            probe_map[rec["instance_id"]] = rec

    tasks = []
    for path in sorted(ahlhbench_dir.glob("*.json")):
        inst = json.loads(path.read_text())
        cert = inst.get("difficulty_certificate", {})
        static = cert.get("static_analysis", {})
        probe = probe_map.get(inst["instance_id"], {})

        # Determine probe status: success only if no probe had an API/error field.
        probes = probe.get("probes", [])
        probe_success = bool(probes) and all(not p.get("error") for p in probes)
        solved_count = probe.get("solved_count", 0)
        probe_hard = probe.get("hard", True) if probe_success else False

        tasks.append({
            "id": inst["instance_id"],
            "repo": inst["repo"],
            "language": inst.get("language", "Unknown"),
            "context_bracket": inst.get("context_bracket", "unknown"),
            "tokens": inst.get("num_context_tokens", 0),
            "gd": static.get("graph_distance", -1),
            "ca": static.get("afferent_coupling", 0),
            "ce": static.get("efferent_coupling", 0),
            "entropy": static.get("change_entropy", 0.0),
            "files": static.get("files_touched", 0),
            "probe_success": probe_success,
            "probe_hard": probe_hard,
            "probe_solved": solved_count,
        })

    out_path = Path("/tmp/ahlhbench_viz_data.json")
    out_path.write_text(json.dumps(tasks, indent=2) + "\n")
    print(f"Wrote {len(tasks)} tasks to {out_path}")


if __name__ == "__main__":
    main()
