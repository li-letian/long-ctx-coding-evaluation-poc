# AHLHBench task environment: denoland__deno-28450
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM rust:1.80

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/denoland/deno.git . && git checkout 64f810d45c12f72818f87308cb3f82be16a88928
