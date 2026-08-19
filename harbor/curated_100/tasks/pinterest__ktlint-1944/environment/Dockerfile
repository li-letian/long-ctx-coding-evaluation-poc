# AHLHBench task environment: pinterest__ktlint-1944
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/pinterest/ktlint.git . && git checkout 542da50fc2e641af7282dc29f82bbf432c1135d7
