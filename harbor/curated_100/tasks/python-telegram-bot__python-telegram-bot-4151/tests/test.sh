#!/bin/bash
# Verifier: apply the embedded test patch, then run the FAIL_TO_PASS tests.
set -u
cd /app

if [ -f /tests/test_patch.patch ]; then
  git apply /tests/test_patch.patch || patch -p1 < /tests/test_patch.patch
fi

mapfile -t F2P < /tests/fail_to_pass.txt
python -m pytest "${F2P[@]}"
