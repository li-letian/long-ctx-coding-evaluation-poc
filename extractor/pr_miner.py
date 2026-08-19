"""Mine GitHub PRs/issues for complex multi-file engineering tasks."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from curator.github_client import GitHubClient


@dataclass
class PullRequestCandidate:
    """A PR that potentially represents a complex cross-file task."""
    repo: str
    pr_number: int
    issue_number: int | None
    title: str
    body: str
    merged_at: str
    base_sha: str
    merge_sha: str
    changed_files: int
    additions: int
    deletions: int
    files: list[dict] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    linked_issue: dict | None = None
    fail_to_pass: str = "[]"

    @property
    def instance_id(self) -> str:
        owner, name = self.repo.split("/")
        ref = self.issue_number or self.pr_number
        return f"{owner}__{name}-{ref}"

    @property
    def file_paths(self) -> list[str]:
        return [f["filename"] for f in self.files]

    @property
    def languages_touched(self) -> set[str]:
        exts = {_ext_to_lang(f["filename"]) for f in self.files}
        exts.discard("unknown")
        return exts


# Mechanical-change heuristics
_DOC_PATTERNS = re.compile(
    r"\.(md|txt|rst|adoc|rdoc|textile)$", re.IGNORECASE
)
_CONFIG_ONLY_PATTERNS = re.compile(
    r"(\.github/|\.gitignore|\.editorconfig|LICENSE|NOTICE|CODEOWNERS)", re.IGNORECASE
)
_RENAME_INDICATORS = {"rename", "move", "relocated"}


def _ext_to_lang(path: str) -> str:
    ext_map = {
        ".py": "Python", ".pyi": "Python", ".pyx": "Python", ".pxd": "Python",
        ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript",
        ".js": "JavaScript", ".jsx": "JavaScript", ".flow": "JavaScript",
        ".jison": "JavaScript", ".graphql": "JavaScript",
        ".go": "Go",
        ".rs": "Rust",
        ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin",
        ".c": "C", ".h": "C", ".y": "C",
        ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++",
        ".cppm": "C++", ".ino": "C++",
        ".rb": "Ruby",
        ".php": "PHP",
        ".swift": "Swift",
        ".cs": "C#",
        ".dart": "Dart",
        ".scala": "Scala",
        ".clj": "Clojure", ".cljc": "Clojure",
        ".hs": "Haskell", ".lhs": "Haskell",
        ".ex": "Elixir", ".exs": "Elixir",
        ".ml": "OCaml", ".mli": "OCaml", ".mll": "OCaml",
        ".re": "ReasonML", ".rei": "ReasonML",
        ".erl": "Erlang",
        ".purs": "PureScript",
        ".lua": "Lua",
        ".civet": "Civet", ".hera": "Civet",
        ".sql": "SQL",
        ".r": "R",
        ".m": "Objective-C", ".mm": "Objective-C",
    }
    for ext, lang in ext_map.items():
        if path.endswith(ext):
            return lang
    return "unknown"


class PRMiner:
    """Extract complex multi-file PRs from GitHub repositories."""

    def __init__(self, client: GitHubClient) -> None:
        self._client = client

    def mine(
        self,
        owner: str,
        name: str,
        min_changed_files: int = 3,
        max_pages: int = 5,
        per_page: int = 30,
    ) -> list[PullRequestCandidate]:
        """Mine merged PRs and return candidates that pass basic filters."""
        candidates = []
        for page in range(1, max_pages + 1):
            prs = self._client.search_complex_prs(
                owner, name,
                min_changed_files=min_changed_files,
                per_page=per_page,
                page=page,
            )
            for pr_data in prs:
                cand = self._build_candidate(owner, name, pr_data)
                if cand and not self._is_mechanical(cand):
                    candidates.append(cand)
        return candidates

    def _build_candidate(
        self, owner: str, name: str, pr: dict
    ) -> PullRequestCandidate | None:
        files = self._client.get_pr_files(owner, name, pr["number"])

        issue_number = self._extract_linked_issue(pr.get("body", "") or "")
        linked_issue = None
        if issue_number:
            try:
                linked_issue = self._client.get_issue(owner, name, issue_number)
            except Exception:
                pass

        return PullRequestCandidate(
            repo=f"{owner}/{name}",
            pr_number=pr["number"],
            issue_number=issue_number,
            title=pr["title"],
            body=pr.get("body") or "",
            merged_at=pr.get("merged_at", ""),
            base_sha=pr["base"]["sha"],
            merge_sha=pr.get("merge_commit_sha", ""),
            changed_files=pr.get("changed_files", 0),
            additions=pr.get("additions", 0),
            deletions=pr.get("deletions", 0),
            files=files,
            labels=[l["name"] for l in pr.get("labels", [])],
            linked_issue=linked_issue,
        )

    @staticmethod
    def _extract_linked_issue(body: str) -> int | None:
        """Extract issue number from PR body (e.g. 'Fixes #123')."""
        patterns = [
            r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)",
            r"#(\d+)",
        ]
        for pat in patterns:
            m = re.search(pat, body, re.IGNORECASE)
            if m:
                return int(m.group(1))
        return None

    @staticmethod
    def _is_mechanical(cand: PullRequestCandidate) -> bool:
        """Filter out doc-only, config-only, rename-only changes."""
        code_files = [
            f for f in cand.files
            if not _DOC_PATTERNS.search(f["filename"])
            and not _CONFIG_ONLY_PATTERNS.search(f["filename"])
        ]
        if not code_files:
            return True

        title_lower = cand.title.lower()
        if any(ind in title_lower for ind in _RENAME_INDICATORS):
            if cand.additions < 20 and cand.deletions < 20:
                return True

        return False
