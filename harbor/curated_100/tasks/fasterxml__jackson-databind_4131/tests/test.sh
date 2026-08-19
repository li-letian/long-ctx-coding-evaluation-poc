#!/bin/bash
# Verifier: apply the embedded test patch, then run the FAIL_TO_PASS tests.
set -u
cd /app

if [ -f /tests/test_patch.patch ]; then
  git apply /tests/test_patch.patch || patch -p1 < /tests/test_patch.patch
fi

./mvnw test || mvn test || ./gradlew test || gradle test
