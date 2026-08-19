# AHLHBench task environment: python-telegram-bot__python-telegram-bot-4151
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM python:3.11

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/python-telegram-bot/python-telegram-bot.git . && git checkout c0716dd34483b302a9c290d4e61b96a7ee941567
