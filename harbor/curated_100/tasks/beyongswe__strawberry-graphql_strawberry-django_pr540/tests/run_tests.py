#!/usr/bin/env python3
"""Run FAIL_TO_PASS + PASS_TO_PASS tests and check all pass."""
import json
import subprocess
import sys
import os

CONFIG_PATH = "/tests/test_config.json"

def main():
    with open(CONFIG_PATH) as f:
        config = json.load(f)

    test_ids = config.get("fail_to_pass", []) + config.get("pass_to_pass", [])
    if not test_ids:
        print("ERROR: No test IDs found in config")
        sys.exit(1)

    print(f"Running {len(test_ids)} tests...")

    cmd = [sys.executable, "-m", "pytest", "-xvs"] + test_ids
    result = subprocess.run(cmd, capture_output=True, text=True)

    print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)

    if result.returncode == 0:
        print("<pytest>true</pytest>")
    else:
        print("<pytest>false</pytest>")

    sys.exit(result.returncode)

if __name__ == "__main__":
    main()
