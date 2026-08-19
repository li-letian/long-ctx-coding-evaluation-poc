# AHLHBench task environment: grafana__loki-18871
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM golang:1.22

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/grafana/loki.git . && git checkout 8e3cd42d74ae6805e1f2b3a469d3d9dee2d8a70f
