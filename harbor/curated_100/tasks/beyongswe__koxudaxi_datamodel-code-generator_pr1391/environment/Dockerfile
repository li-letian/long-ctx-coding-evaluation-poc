FROM hub.byted.org/bandai/swe.swe-python-fanzhe-stage4:1801

WORKDIR /workspace/datamodel-code-generator

RUN mkdir -p /logs/verifier /logs/agent

RUN git clean -fdx -e '*.egg-info' -e '.tox' -e '.venv' && git reset --hard HEAD && git checkout -b realswe && git config user.email 'realswe@example.com' && git config user.name 'realswe-engine' && rm -f .git/packed-refs && find .git/refs/heads -type f ! -name 'realswe' -delete && rm -rf .git/refs/tags .git/refs/remotes && git reflog expire --expire=now --all && git gc --prune=now --aggressive
