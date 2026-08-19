# AHLHBench task environment: pinterest__ktlint-2087
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/pinterest/ktlint.git . && git checkout cbee82230f47e043fbf9254344626f8a0665f45c
