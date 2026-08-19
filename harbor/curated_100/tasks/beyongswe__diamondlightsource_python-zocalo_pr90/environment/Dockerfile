FROM hub.byted.org/bandai/swe.swe-python-fanzhe-stage3:213

WORKDIR /workspace/python-zocalo

RUN mkdir -p /logs/verifier /logs/agent

RUN git clean -fdx -e '*.egg-info' -e '.tox' -e '.venv' && git reset --hard HEAD && git checkout e8189b78f204c4ccd0372dff7759da607eb6f343 && git clean -fdx -e '*.egg-info' -e '.tox' -e '.venv' && git reset --hard HEAD && git checkout -b realswe && git config user.email 'realswe@example.com' && git config user.name 'realswe-engine' && rm -f .git/packed-refs && find .git/refs/heads -type f ! -name 'realswe' -delete && rm -rf .git/refs/tags .git/refs/remotes && git reflog expire --expire=now --all && git gc --prune=now --aggressive
