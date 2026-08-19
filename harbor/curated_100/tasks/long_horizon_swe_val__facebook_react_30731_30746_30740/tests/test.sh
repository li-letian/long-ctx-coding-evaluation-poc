#!/bin/bash
set -uxo pipefail

# Create log directory
mkdir -p /logs/verifier

# Environment setup (matching Dockerfile)
export PATH=/testbed/node_modules/.bin:$PATH
cd /testbed

# Run ALL tests (current PR + regression tests from prior PRs)
if pytest --no-header -rA --tb=short /tests/*.py; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi
