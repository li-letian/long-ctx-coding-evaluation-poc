# AHLHBench task environment: wordpress-mobile__WordPress-Android-19482
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/wordpress-mobile/WordPress-Android.git . && git checkout 7098fa0250fb779b25562afe2f274c89018a5154
