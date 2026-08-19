# AHLHBench task environment: grafana__loki-17172
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM golang:1.22

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/grafana/loki.git . && git checkout 6d481c62cdbf50699d1ef48df983c9cfdf66658d
