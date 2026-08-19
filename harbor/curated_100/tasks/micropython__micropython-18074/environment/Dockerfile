# AHLHBench task environment: micropython__micropython-18074
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM gcc:13

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/micropython/micropython.git . && git checkout 4c9ce826cbfbd99cff10cc933064f87a13bee4ac
