# AHLHBench task environment: commons-app__apps-android-commons-5875
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/commons-app/apps-android-commons.git . && git checkout f1205c19be7dccefc2b65f4d4c95bfb36c06c23c
