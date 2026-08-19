# AHLHBench task environment: fasterxml__jackson-databind_4131
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/fasterxml/jackson-databind.git . && git checkout ebf2a82760fda04fdfd20cb1c3f3e7adf9f6b3b2
