# AHLHBench task environment: Azure__azure-cli-2914
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM python:3.11

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/Azure/azure-cli.git . && git checkout 3699ef7fdefc8c40fa76ebd83976fc8d4a0b92d1
