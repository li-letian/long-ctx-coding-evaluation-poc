"""Curated registry of candidate repositories for long-context evaluation.

Provides a seed list of 10-15 large-scale, multi-language, actively maintained
open-source repositories spanning diverse domains and languages.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Iterator

from .github_client import GitHubClient
from .repo_scorer import RepoScorer, RepoScore


@dataclass
class RepoEntry:
    """A curated repository entry with scoring metadata."""
    owner: str
    name: str
    language: str
    domain: str
    description: str
    score: RepoScore | None = None
    tags: list[str] = field(default_factory=list)

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


# Seed list: diverse languages, domains, and scales
SEED_REPOS: list[RepoEntry] = [
    RepoEntry("pallets", "flask", "Python", "web_framework",
              "Lightweight WSGI web framework", tags=["python", "web", "microframework"]),
    RepoEntry("tiangolo", "fastapi", "Python", "web_framework",
              "High-performance async Python web framework", tags=["python", "web", "async"]),
    RepoEntry("django", "django", "Python", "web_framework",
              "Full-stack Python web framework", tags=["python", "web", "enterprise"]),
    RepoEntry("microsoft", "vscode", "TypeScript", "ide",
              "Visual Studio Code editor", tags=["typescript", "electron", "ide"]),
    RepoEntry("vercel", "next.js", "TypeScript", "web_framework",
              "React framework for production", tags=["typescript", "react", "ssr"]),
    RepoEntry("kubernetes", "kubernetes", "Go", "infrastructure",
              "Container orchestration platform", tags=["go", "cloud", "distributed"]),
    RepoEntry("golang", "go", "Go", "language_runtime",
              "The Go programming language", tags=["go", "compiler", "runtime"]),
    RepoEntry("rust-lang", "rust", "Rust", "language_runtime",
              "The Rust programming language", tags=["rust", "compiler", "systems"]),
    RepoEntry("apache", "kafka", "Java", "messaging",
              "Distributed event streaming platform", tags=["java", "distributed", "streaming"]),
    RepoEntry("spring-projects", "spring-boot", "Java", "web_framework",
              "Spring Boot enterprise Java framework", tags=["java", "enterprise", "web"]),
    RepoEntry("redis", "redis", "C", "database",
              "In-memory data structure store", tags=["c", "database", "performance"]),
    RepoEntry("pytorch", "pytorch", "C++", "ml_framework",
              "Machine learning framework", tags=["python", "cpp", "ml"]),
    RepoEntry("facebook", "react", "JavaScript", "ui_framework",
              "Declarative UI library", tags=["javascript", "ui", "frontend"]),
    RepoEntry("ansible", "ansible", "Python", "devops",
              "IT automation platform", tags=["python", "devops", "configuration"]),
    RepoEntry("tokio-rs", "tokio", "Rust", "async_runtime",
              "Async runtime for Rust", tags=["rust", "async", "networking"]),
]


class RepoRegistry:
    """Manages the curated repository list with scoring and persistence."""

    def __init__(self, entries: list[RepoEntry] | None = None) -> None:
        self._entries = {e.full_name: e for e in (entries or SEED_REPOS)}

    def __iter__(self) -> Iterator[RepoEntry]:
        return iter(self._entries.values())

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, full_name: str) -> RepoEntry | None:
        return self._entries.get(full_name)

    def add(self, entry: RepoEntry) -> None:
        self._entries[entry.full_name] = entry

    def score_all(self, client: GitHubClient, verbose: bool = False) -> list[RepoScore]:
        """Fetch metadata and score every repo in the registry."""
        scores = []
        for entry in self._entries.values():
            if verbose:
                print(f"Scoring {entry.full_name}...")
            try:
                meta = client.get_repo(entry.owner, entry.name)
                entry.score = RepoScorer.score(meta)
                scores.append(entry.score)
            except Exception as e:
                if verbose:
                    print(f"  Error scoring {entry.full_name}: {e}")
        scores.sort(key=lambda s: s.composite, reverse=True)
        return scores

    def top_n(self, n: int) -> list[RepoEntry]:
        """Return top N repos by composite score (must call score_all first)."""
        scored = [e for e in self._entries.values() if e.score is not None]
        scored.sort(key=lambda e: e.score.composite, reverse=True)
        return scored[:n]

    # ── Persistence ───────────────────────────────────────────────────

    def save(self, path: Path) -> None:
        data = []
        for entry in self._entries.values():
            d = {
                "owner": entry.owner,
                "name": entry.name,
                "language": entry.language,
                "domain": entry.domain,
                "description": entry.description,
                "tags": entry.tags,
            }
            if entry.score:
                d["score"] = {
                    "composite": round(entry.score.composite, 4),
                    "details": entry.score.details,
                }
            data.append(d)
        path.write_text(json.dumps(data, indent=2) + "\n")

    @classmethod
    def load(cls, path: Path) -> "RepoRegistry":
        data = json.loads(path.read_text())
        entries = []
        for d in data:
            entries.append(RepoEntry(
                owner=d["owner"],
                name=d["name"],
                language=d["language"],
                domain=d["domain"],
                description=d["description"],
                tags=d.get("tags", []),
            ))
        return cls(entries)
