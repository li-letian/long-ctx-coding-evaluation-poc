# AHLHBench task environment: long_horizon_swe_val__dynamorio_dynamorio_6823_6826_6833_6851_6855_7018
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM gcc:13

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/dynamorio/dynamorio.git . && git checkout 05907d3a2958ace5f91b2bfcbaae8d59a2afbec4
