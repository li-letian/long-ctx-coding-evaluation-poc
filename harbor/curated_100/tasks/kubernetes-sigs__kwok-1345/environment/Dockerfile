# AHLHBench task environment: kubernetes-sigs__kwok-1345
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM golang:1.22

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/kubernetes-sigs/kwok.git . && git checkout 78c7c47231ee79c080e2451b6fc028124007981d
