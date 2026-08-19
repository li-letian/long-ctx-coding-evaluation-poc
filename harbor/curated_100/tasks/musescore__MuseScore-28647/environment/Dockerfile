# AHLHBench task environment: musescore__MuseScore-28647
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM gcc:13

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/musescore/MuseScore.git . && git checkout 88888d883e903bc45f7e75c199a02447e5c509f3
