# AHLHBench task environment: dtolnay__cxx-839
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM rust:1.80

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/dtolnay/cxx.git . && git checkout c5f472ef62f6307521cb1fe8a76a204438a6eee0
