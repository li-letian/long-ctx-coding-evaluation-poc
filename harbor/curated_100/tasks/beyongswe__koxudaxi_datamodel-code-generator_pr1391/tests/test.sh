#!/bin/bash
set -uo pipefail

cd /workspace/datamodel-code-generator

# Apply fail-to-pass test patch (introduces the new tests)
if [ -f /tests/f2p_patch.diff ] && [ -s /tests/f2p_patch.diff ]; then
    echo "Applying f2p_patch..."
    git apply --verbose /tests/f2p_patch.diff 2>&1 || \
    git apply --verbose --reject /tests/f2p_patch.diff 2>&1 || \
    patch --fuzz=5 -p1 -i /tests/f2p_patch.diff 2>&1 || \
    echo "WARNING: f2p_patch application failed"
fi

# Write f2p_script (the test file)
if [ -f /tests/f2p_script.py ] && [ -s /tests/f2p_script.py ]; then
    echo "Copying f2p_script to test_fail_to_pass.py..."
    cp /tests/f2p_script.py /workspace/datamodel-code-generator/test_fail_to_pass.py
fi

# Install package if setup.py/pyproject.toml exists
if [ -f setup.py ] || [ -f pyproject.toml ]; then
    pip install -e . 2>&1 || true
fi

# Run all tests from config
echo "Running tests..."
python3 /tests/run_tests.py
exit_code=$?

mkdir -p /logs/verifier
if [ "$exit_code" -eq 0 ]; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi

exit "$exit_code"
