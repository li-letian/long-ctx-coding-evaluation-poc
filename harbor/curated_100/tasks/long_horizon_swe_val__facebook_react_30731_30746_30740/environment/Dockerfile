# AHLHBench task environment: long_horizon_swe_val__facebook_react_30731_30746_30740
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM node:20

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/facebook/react.git . && git checkout 0fa9476b9b9b7e284fb6ebe7e1c46a6a6ae85f27
