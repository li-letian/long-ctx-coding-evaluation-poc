# AHLHBench task environment: thunderbird__thunderbird-android-6600
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM eclipse-temurin:17

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/thunderbird/thunderbird-android.git . && git checkout 7dd0ed79c4734cb1454ec8a028e6610ac3871496
