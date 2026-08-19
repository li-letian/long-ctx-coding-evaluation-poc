# AHLHBench task environment: streetcomplete__StreetComplete-4768
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/streetcomplete/StreetComplete.git . && git checkout 28201b16b9cfa6c46b2922fa94e0d60e8c65e32d
