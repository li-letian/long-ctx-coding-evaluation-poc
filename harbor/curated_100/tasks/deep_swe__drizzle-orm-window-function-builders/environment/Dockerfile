# AHLHBench task environment: deep_swe__drizzle-orm-window-function-builders
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM node:20

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/drizzle-team/drizzle-orm.git . && git checkout e8e6edfef5ca69c6188d320388ad440265911057
