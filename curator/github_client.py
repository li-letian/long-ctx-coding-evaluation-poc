"""Lightweight GitHub REST API client for repository metadata collection."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx

GH_API = "https://api.github.com"
DEFAULT_TIMEOUT = 30.0


@dataclass
class RepoMetadata:
    owner: str
    name: str
    full_name: str
    stars: int
    forks: int
    open_issues: int
    language: str | None
    languages: dict[str, int]  # language -> bytes
    size_kb: int
    default_branch: str
    has_ci: bool
    topics: list[str]
    created_at: str
    updated_at: str
    pushed_at: str
    license: str | None
    description: str


class GitHubClient:
    """Thin wrapper around the GitHub REST API using httpx."""

    def __init__(self, token: str | None = None) -> None:
        self._token = token or os.environ.get("GITHUB_TOKEN", "")
        headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        self._client = httpx.Client(
            base_url=GH_API,
            headers=headers,
            timeout=DEFAULT_TIMEOUT,
            follow_redirects=True,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "GitHubClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ── Core API helpers ──────────────────────────────────────────────

    def _get(self, path: str, params: dict | None = None) -> dict:
        resp = self._client.get(path, params=params)
        resp.raise_for_status()
        return resp.json()

    def _get_list(self, path: str, params: dict | None = None) -> list[dict]:
        resp = self._client.get(path, params=params)
        resp.raise_for_status()
        return resp.json()

    # ── Repository metadata ───────────────────────────────────────────

    def get_repo(self, owner: str, name: str) -> RepoMetadata:
        data = self._get(f"/repos/{owner}/{name}")
        languages = self._get_languages(owner, name)
        has_ci = self._check_ci(owner, name)
        return RepoMetadata(
            owner=owner,
            name=name,
            full_name=data["full_name"],
            stars=data["stargazers_count"],
            forks=data["forks_count"],
            open_issues=data["open_issues_count"],
            language=data.get("language"),
            languages=languages,
            size_kb=data["size"],
            default_branch=data["default_branch"],
            has_ci=has_ci,
            topics=data.get("topics", []),
            created_at=data["created_at"],
            updated_at=data["updated_at"],
            pushed_at=data["pushed_at"],
            license=(data.get("license") or {}).get("spdx_id"),
            description=data.get("description", ""),
        )

    def _get_languages(self, owner: str, name: str) -> dict[str, int]:
        return self._get(f"/repos/{owner}/{name}/languages")

    def _check_ci(self, owner: str, name: str) -> bool:
        """Check whether the repo has GitHub Actions workflows."""
        try:
            workflows = self._get(f"/repos/{owner}/{name}/actions/workflows")
            return workflows.get("total_count", 0) > 0
        except httpx.HTTPStatusError:
            return False

    # ── PR / Issue queries ────────────────────────────────────────────

    def search_complex_prs(
        self,
        owner: str,
        name: str,
        min_changed_files: int = 5,
        per_page: int = 30,
        page: int = 1,
    ) -> list[dict]:
        """Fetch merged PRs using search API and filter by changed file count client-side."""
        query = f"repo:{owner}/{name} is:pr is:merged"
        resp = self._get(
            "/search/issues",
            params={
                "q": query,
                "sort": "updated",
                "order": "desc",
                "per_page": per_page,
                "page": page,
            },
        )
        prs = resp.get("items", [])
        candidates = []
        for pr in prs:
            detail = self._get(f"/repos/{owner}/{name}/pulls/{pr['number']}")
            if detail.get("changed_files", 0) >= min_changed_files:
                candidates.append(detail)
        return candidates

    def get_pr_files(self, owner: str, name: str, pr_number: int) -> list[dict]:
        return self._get_list(
            f"/repos/{owner}/{name}/pulls/{pr_number}/files",
            params={"per_page": 100},
        )

    def get_issue(self, owner: str, name: str, issue_number: int) -> dict:
        return self._get(f"/repos/{owner}/{name}/issues/{issue_number}")

    def get_issue_comments(self, owner: str, name: str, issue_number: int) -> list[dict]:
        return self._get_list(
            f"/repos/{owner}/{name}/issues/{issue_number}/comments",
            params={"per_page": 100},
        )
