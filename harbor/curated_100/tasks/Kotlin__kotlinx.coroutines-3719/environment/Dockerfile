# AHLHBench task environment: Kotlin__kotlinx.coroutines-3719
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/Kotlin/kotlinx.coroutines.git . && git checkout 2653cd23991bcac4ed75018c5a3130f71df77cc2
