# AHLHBench task environment: lightdash__lightdash-15838
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM node:20

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/lightdash/lightdash.git . && git checkout e9817798d50e57e75fb47168608ad65073edb6ec
