# AHLHBench task environment: RDFLib__rdflib-1968
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM python:3.11

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/RDFLib/rdflib.git . && git checkout 131d9e66e8515aa81d776969d42f58c72bc68f86
