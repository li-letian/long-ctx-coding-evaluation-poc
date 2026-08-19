# AHLHBench task environment: avaloniaui__avalonia-16090
# Base image chosen by primary language; clone the repo at the task's base commit.
# NOT built/verified in this release — tune per-repo dependencies before use.
FROM mcr.microsoft.com/dotnet/sdk:8.0

RUN command -v git >/dev/null 2>&1 || \
    (apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*)

WORKDIR /app
RUN git clone https://github.com/AvaloniaUI/Avalonia.git . && git checkout 34558f25e0489e4c231c6217dfcf0c949b9ac5c6
