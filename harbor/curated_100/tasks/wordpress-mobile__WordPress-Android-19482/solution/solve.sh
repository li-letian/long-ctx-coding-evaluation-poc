#!/bin/bash
# Oracle solution: apply the gold patch.
set -e
cd /app
git apply /solution/gold.patch || patch -p1 < /solution/gold.patch
