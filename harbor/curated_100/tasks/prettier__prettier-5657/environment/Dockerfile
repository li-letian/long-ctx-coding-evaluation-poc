# AHLHBench task environment: prettier__prettier-5657
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM node:20

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/prettier/prettier.git . && git checkout f94f63b040f881e182c0ffe5efcf7ba3e1053090
