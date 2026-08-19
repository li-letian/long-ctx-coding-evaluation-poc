# AHLHBench task environment: rust-analyzer__rust-analyzer-1657
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM rust:1.80

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/rust-analyzer/rust-analyzer.git . && git checkout c9718691043b041f5db878caea687b5a029d4475
