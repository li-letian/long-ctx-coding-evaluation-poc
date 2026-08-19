# AHLHBench task environment: spaze__phpstan-disallowed-calls-107
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM php:8.3-cli

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/spaze/phpstan-disallowed-calls.git . && git checkout a16e9219f02c3b70099fe640abbb39b0452aa8d4
