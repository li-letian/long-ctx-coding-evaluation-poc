# AHLHBench task environment: ponylang__ponyc-4588
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM gcc:13

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/ponylang/ponyc.git . && git checkout e5398b7ab793e2b11f930aa375b9212887614b03
