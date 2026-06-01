"""Curated registry of candidate repositories for long-context evaluation.

Provides a seed list of large-scale, multi-language, actively maintained
open-source repositories spanning diverse domains and languages.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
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


def _repo(
    owner: str,
    name: str,
    language: str,
    domain: str,
    description: str,
    tags: list[str],
) -> RepoEntry:
    return RepoEntry(owner, name, language, domain, description, tags=tags)


# Week-1 seed list: 80 repos across 10+ language ecosystems and production domains.
SEED_REPOS: list[RepoEntry] = [
    _repo(
        "django",
        "django",
        "Python",
        "web_framework",
        "Full-stack Python web framework",
        ["python", "web", "enterprise"],
    ),
    _repo(
        "pallets",
        "flask",
        "Python",
        "web_framework",
        "Lightweight WSGI web framework",
        ["python", "web", "microframework"],
    ),
    _repo(
        "tiangolo",
        "fastapi",
        "Python",
        "web_framework",
        "High-performance async Python web framework",
        ["python", "web", "async"],
    ),
    _repo(
        "pandas-dev",
        "pandas",
        "Python",
        "data_tooling",
        "Data analysis and manipulation toolkit",
        ["python", "data", "analytics"],
    ),
    _repo(
        "numpy",
        "numpy",
        "Python",
        "scientific_computing",
        "Array computing library for Python",
        ["python", "c", "scientific"],
    ),
    _repo(
        "scikit-learn",
        "scikit-learn",
        "Python",
        "ml_framework",
        "Machine learning library for Python",
        ["python", "ml", "scientific"],
    ),
    _repo(
        "apache",
        "airflow",
        "Python",
        "workflow_orchestration",
        "Workflow orchestration platform",
        ["python", "workflow", "data"],
    ),
    _repo(
        "ansible",
        "ansible",
        "Python",
        "devops",
        "IT automation platform",
        ["python", "devops", "configuration"],
    ),
    _repo(
        "home-assistant",
        "core",
        "Python",
        "automation",
        "Home automation platform core",
        ["python", "iot", "automation"],
    ),
    _repo(
        "ray-project",
        "ray",
        "Python",
        "distributed_ml",
        "Distributed compute framework for AI workloads",
        ["python", "cpp", "distributed"],
    ),
    _repo(
        "pytorch",
        "pytorch",
        "C++",
        "ml_framework",
        "Machine learning framework",
        ["python", "cpp", "ml"],
    ),
    _repo(
        "tensorflow",
        "tensorflow",
        "C++",
        "ml_framework",
        "End-to-end machine learning platform",
        ["cpp", "python", "ml"],
    ),
    _repo(
        "microsoft",
        "vscode",
        "TypeScript",
        "ide",
        "Visual Studio Code editor",
        ["typescript", "electron", "ide"],
    ),
    _repo(
        "microsoft",
        "TypeScript",
        "TypeScript",
        "language_runtime",
        "TypeScript language and compiler",
        ["typescript", "compiler", "language"],
    ),
    _repo(
        "vercel",
        "next.js",
        "TypeScript",
        "web_framework",
        "React framework for production",
        ["typescript", "react", "ssr"],
    ),
    _repo(
        "angular",
        "angular",
        "TypeScript",
        "web_framework",
        "Angular web application framework",
        ["typescript", "frontend", "framework"],
    ),
    _repo(
        "vuejs",
        "core",
        "TypeScript",
        "ui_framework",
        "Vue.js core framework",
        ["typescript", "frontend", "ui"],
    ),
    _repo(
        "electron",
        "electron",
        "C++",
        "desktop_runtime",
        "Build cross-platform desktop apps with web technologies",
        ["cpp", "typescript", "desktop"],
    ),
    _repo(
        "elastic",
        "kibana",
        "TypeScript",
        "observability",
        "Analytics and visualization platform for Elasticsearch",
        ["typescript", "observability", "dashboard"],
    ),
    _repo(
        "nodejs",
        "node",
        "JavaScript",
        "language_runtime",
        "Node.js JavaScript runtime",
        ["javascript", "cpp", "runtime"],
    ),
    _repo(
        "facebook",
        "react",
        "JavaScript",
        "ui_framework",
        "Declarative UI library",
        ["javascript", "ui", "frontend"],
    ),
    _repo(
        "webpack",
        "webpack",
        "JavaScript",
        "build_tool",
        "JavaScript module bundler",
        ["javascript", "build", "frontend"],
    ),
    _repo(
        "grafana",
        "grafana",
        "Go",
        "observability",
        "Observability and dashboard platform",
        ["go", "typescript", "observability"],
    ),
    _repo(
        "kubernetes",
        "kubernetes",
        "Go",
        "infrastructure",
        "Container orchestration platform",
        ["go", "cloud", "distributed"],
    ),
    _repo(
        "moby",
        "moby",
        "Go",
        "infrastructure",
        "Container engine components",
        ["go", "containers", "runtime"],
    ),
    _repo(
        "hashicorp",
        "terraform",
        "Go",
        "infrastructure",
        "Infrastructure as code tool",
        ["go", "cloud", "iac"],
    ),
    _repo(
        "prometheus",
        "prometheus",
        "Go",
        "observability",
        "Monitoring system and time-series database",
        ["go", "monitoring", "metrics"],
    ),
    _repo(
        "etcd-io",
        "etcd",
        "Go",
        "distributed_system",
        "Distributed reliable key-value store",
        ["go", "distributed", "consensus"],
    ),
    _repo(
        "cockroachdb",
        "cockroach",
        "Go",
        "database",
        "Distributed SQL database",
        ["go", "database", "distributed"],
    ),
    _repo(
        "go-gitea",
        "gitea",
        "Go",
        "developer_tooling",
        "Self-hosted Git service",
        ["go", "git", "devtool"],
    ),
    _repo(
        "golang",
        "go",
        "Go",
        "language_runtime",
        "The Go programming language",
        ["go", "compiler", "runtime"],
    ),
    _repo(
        "rust-lang",
        "rust",
        "Rust",
        "language_runtime",
        "The Rust programming language",
        ["rust", "compiler", "systems"],
    ),
    _repo(
        "rust-lang",
        "cargo",
        "Rust",
        "package_manager",
        "Rust package manager and build tool",
        ["rust", "build", "package-manager"],
    ),
    _repo(
        "tokio-rs",
        "tokio",
        "Rust",
        "async_runtime",
        "Async runtime for Rust",
        ["rust", "async", "networking"],
    ),
    _repo(
        "tauri-apps",
        "tauri",
        "Rust",
        "desktop_runtime",
        "Framework for desktop apps with web frontends",
        ["rust", "typescript", "desktop"],
    ),
    _repo(
        "swc-project",
        "swc",
        "Rust",
        "compiler",
        "Extensible JavaScript and TypeScript compiler",
        ["rust", "typescript", "compiler"],
    ),
    _repo(
        "tikv",
        "tikv",
        "Rust",
        "database",
        "Distributed transactional key-value database",
        ["rust", "database", "distributed"],
    ),
    _repo(
        "spring-projects",
        "spring-boot",
        "Java",
        "web_framework",
        "Spring Boot enterprise Java framework",
        ["java", "enterprise", "web"],
    ),
    _repo(
        "spring-projects",
        "spring-framework",
        "Java",
        "web_framework",
        "Spring Framework core project",
        ["java", "enterprise", "framework"],
    ),
    _repo(
        "apache",
        "kafka",
        "Java",
        "messaging",
        "Distributed event streaming platform",
        ["java", "distributed", "streaming"],
    ),
    _repo(
        "elastic",
        "elasticsearch",
        "Java",
        "search",
        "Distributed search and analytics engine",
        ["java", "search", "distributed"],
    ),
    _repo(
        "apache",
        "hadoop",
        "Java",
        "data_platform",
        "Distributed storage and processing framework",
        ["java", "data", "distributed"],
    ),
    _repo(
        "apache",
        "spark",
        "Scala",
        "data_platform",
        "Unified analytics engine for large-scale data",
        ["scala", "java", "data"],
    ),
    _repo(
        "apache",
        "cassandra",
        "Java",
        "database",
        "Distributed wide-column database",
        ["java", "database", "distributed"],
    ),
    _repo(
        "keycloak",
        "keycloak",
        "Java",
        "identity",
        "Identity and access management platform",
        ["java", "security", "identity"],
    ),
    _repo(
        "redis",
        "redis",
        "C",
        "database",
        "In-memory data structure store",
        ["c", "database", "performance"],
    ),
    _repo(
        "postgres",
        "postgres",
        "C",
        "database",
        "PostgreSQL database mirror",
        ["c", "database", "sql"],
    ),
    _repo(
        "git",
        "git",
        "C",
        "version_control",
        "Git version control system",
        ["c", "vcs", "developer-tooling"],
    ),
    _repo(
        "llvm",
        "llvm-project",
        "C++",
        "compiler",
        "LLVM compiler infrastructure",
        ["cpp", "compiler", "toolchain"],
    ),
    _repo(
        "opencv",
        "opencv",
        "C++",
        "computer_vision",
        "Open source computer vision library",
        ["cpp", "computer-vision", "ml"],
    ),
    _repo(
        "flutter",
        "flutter",
        "Dart",
        "ui_framework",
        "Cross-platform UI toolkit",
        ["dart", "mobile", "frontend"],
    ),
    _repo(
        "dotnet",
        "runtime",
        "C#",
        "language_runtime",
        ".NET runtime, libraries, and shared host",
        ["csharp", "runtime", "systems"],
    ),
    _repo(
        "dotnet",
        "aspnetcore",
        "C#",
        "web_framework",
        "ASP.NET Core web framework",
        ["csharp", "web", "enterprise"],
    ),
    _repo(
        "denoland",
        "deno",
        "Rust",
        "language_runtime",
        "Modern JavaScript and TypeScript runtime",
        ["rust", "typescript", "runtime"],
    ),
    _repo(
        "supabase",
        "supabase",
        "TypeScript",
        "backend_platform",
        "Open source Firebase alternative",
        ["typescript", "database", "platform"],
    ),
    _repo(
        "prisma",
        "prisma",
        "TypeScript",
        "orm",
        "TypeScript ORM and database toolkit",
        ["typescript", "database", "orm"],
    ),
    _repo(
        "strapi",
        "strapi",
        "TypeScript",
        "cms",
        "Open source headless CMS",
        ["typescript", "cms", "backend"],
    ),
    _repo(
        "mui",
        "material-ui",
        "TypeScript",
        "ui_framework",
        "React component library and design system",
        ["typescript", "react", "ui"],
    ),
    _repo(
        "apache",
        "flink",
        "Java",
        "data_platform",
        "Stream processing framework",
        ["java", "streaming", "data"],
    ),
    _repo(
        "apache",
        "beam",
        "Java",
        "data_platform",
        "Unified batch and streaming programming model",
        ["java", "python", "data"],
    ),
    _repo(
        "trinodb",
        "trino",
        "Java",
        "query_engine",
        "Distributed SQL query engine",
        ["java", "sql", "distributed"],
    ),
    _repo(
        "jenkinsci",
        "jenkins",
        "Java",
        "ci",
        "Automation server for building and deploying software",
        ["java", "ci", "devops"],
    ),
    _repo(
        "bazelbuild",
        "bazel",
        "Java",
        "build_tool",
        "Fast, scalable, multi-language build system",
        ["java", "build", "starlark"],
    ),
    _repo(
        "gradle",
        "gradle",
        "Java",
        "build_tool",
        "Build automation tool",
        ["java", "groovy", "build"],
    ),
    _repo(
        "JetBrains",
        "kotlin",
        "Kotlin",
        "language_runtime",
        "Kotlin programming language",
        ["kotlin", "compiler", "language"],
    ),
    _repo(
        "ClickHouse",
        "ClickHouse",
        "C++",
        "database",
        "Column-oriented database management system",
        ["cpp", "database", "analytics"],
    ),
    _repo(
        "mongodb",
        "mongo",
        "C++",
        "database",
        "MongoDB database server",
        ["cpp", "database", "distributed"],
    ),
    _repo(
        "ceph",
        "ceph",
        "C++",
        "storage",
        "Distributed object, block, and file storage",
        ["cpp", "storage", "distributed"],
    ),
    _repo(
        "envoyproxy",
        "envoy",
        "C++",
        "proxy",
        "Cloud-native edge and service proxy",
        ["cpp", "proxy", "networking"],
    ),
    _repo(
        "godotengine",
        "godot",
        "C++",
        "game_engine",
        "Cross-platform game engine",
        ["cpp", "game-engine", "editor"],
    ),
    _repo(
        "apache",
        "doris",
        "C++",
        "data_warehouse",
        "MPP analytical database",
        ["cpp", "java", "analytics"],
    ),
    _repo(
        "apache",
        "arrow",
        "C++",
        "data_platform",
        "Columnar in-memory analytics format and libraries",
        ["cpp", "data", "analytics"],
    ),
    _repo(
        "istio",
        "istio",
        "Go",
        "service_mesh",
        "Service mesh for cloud-native applications",
        ["go", "networking", "kubernetes"],
    ),
    _repo(
        "containerd",
        "containerd",
        "Go",
        "container_runtime",
        "Industry-standard container runtime",
        ["go", "containers", "runtime"],
    ),
    _repo(
        "helm",
        "helm",
        "Go",
        "devops",
        "Kubernetes package manager",
        ["go", "kubernetes", "devops"],
    ),
    _repo(
        "argoproj",
        "argo-cd",
        "Go",
        "devops",
        "Declarative continuous delivery for Kubernetes",
        ["go", "kubernetes", "cd"],
    ),
    _repo(
        "open-telemetry",
        "opentelemetry-collector",
        "Go",
        "observability",
        "Telemetry collection and processing service",
        ["go", "observability", "telemetry"],
    ),
    _repo(
        "influxdata",
        "telegraf",
        "Go",
        "observability",
        "Plugin-driven server agent for metrics collection",
        ["go", "metrics", "observability"],
    ),
    _repo(
        "rails",
        "rails",
        "Ruby",
        "web_framework",
        "Ruby on Rails web framework",
        ["ruby", "web", "enterprise"],
    ),
    _repo(
        "rustdesk",
        "rustdesk",
        "Rust",
        "remote_desktop",
        "Remote desktop software",
        ["rust", "desktop", "networking"],
    ),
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
        path.parent.mkdir(parents=True, exist_ok=True)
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
