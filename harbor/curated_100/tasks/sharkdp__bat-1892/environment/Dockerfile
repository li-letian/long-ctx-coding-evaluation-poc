# AHLHBench task environment: sharkdp__bat-1892
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM rust:1.80

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/sharkdp/bat.git . && git checkout 59d4cfb75c1a17a26b2b38956ee08d8c53f04e04
