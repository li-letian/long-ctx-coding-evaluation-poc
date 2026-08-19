# AHLHBench task environment: apache__arrow-47183
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM gcc:13

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/apache/arrow.git . && git checkout f9301c0ba8a7ed1b0b63275cfdd4c44c26b04675
