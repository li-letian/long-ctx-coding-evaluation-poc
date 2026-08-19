# AHLHBench task environment: webpack__webpack-19852
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM node:20

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/webpack/webpack.git . && git checkout 8092e4212403dab32075ca3f306d19cbf44db141
