# AHLHBench task environment: Automattic__harper-1737
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM rust:1.80

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/Automattic/harper.git . && git checkout 0ab72bdd0860471f4d88ac86e7b97c09eefc6ad4
