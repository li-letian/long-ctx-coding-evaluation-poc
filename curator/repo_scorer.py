"""Multi-signal scoring of repository suitability for long-context evaluation."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from dataclasses import dataclass, field

from .github_client import RepoMetadata


@dataclass
class RepoScore:
    """Weighted composite score for a candidate repository."""
    repo: str
    size_score: float = 0.0
    language_diversity_score: float = 0.0
    activity_score: float = 0.0
    ci_score: float = 0.0
    issue_density_score: float = 0.0
    star_score: float = 0.0
    composite: float = 0.0
    details: dict = field(default_factory=dict)


# Weight configuration — emphasizes size and language diversity
WEIGHTS = {
    "size": 0.20,
    "language_diversity": 0.20,
    "activity": 0.15,
    "ci": 0.10,
    "issue_density": 0.20,
    "stars": 0.15,
}


class RepoScorer:
    """Score repositories on multiple axes relevant to long-context benchmark curation."""

    @staticmethod
    def score(meta: RepoMetadata) -> RepoScore:
        s = RepoScore(repo=meta.full_name)

        # Size: log-scaled, cap at 5M KB (~5 GB)
        size_kb = max(meta.size_kb, 1)
        s.size_score = min(1.0, _log_normalize(size_kb, low=10_000, high=5_000_000))

        # Language diversity: count of languages with >=1% share
        total_bytes = max(sum(meta.languages.values()), 1)
        significant_langs = [
            lang for lang, b in meta.languages.items() if b / total_bytes >= 0.01
        ]
        s.language_diversity_score = min(1.0, len(significant_langs) / 6.0)

        # Activity: recency of pushes. Very recent repos get full credit, and
        # repos inactive for more than a year are down-weighted aggressively.
        s.activity_score = _recency_score(meta.pushed_at)

        # CI presence
        s.ci_score = 1.0 if meta.has_ci else 0.0

        # Issue density: proxy for problem richness
        s.issue_density_score = min(1.0, _log_normalize(meta.open_issues, low=50, high=5000))

        # Stars: community validation
        s.star_score = min(1.0, _log_normalize(meta.stars, low=1000, high=100_000))

        # Composite
        s.composite = (
            WEIGHTS["size"] * s.size_score
            + WEIGHTS["language_diversity"] * s.language_diversity_score
            + WEIGHTS["activity"] * s.activity_score
            + WEIGHTS["ci"] * s.ci_score
            + WEIGHTS["issue_density"] * s.issue_density_score
            + WEIGHTS["stars"] * s.star_score
        )

        s.details = {
            "size_kb": meta.size_kb,
            "languages": list(meta.languages.keys()),
            "significant_languages": significant_langs,
            "stars": meta.stars,
            "open_issues": meta.open_issues,
            "has_ci": meta.has_ci,
            "pushed_at": meta.pushed_at,
            "updated_at": meta.updated_at,
        }
        return s


def _log_normalize(value: float, low: float, high: float) -> float:
    """Log-scale normalization to [0, 1]."""
    if value <= low:
        return 0.0
    if value >= high:
        return 1.0
    return math.log(value / low) / math.log(high / low)


def _recency_score(pushed_at: str | None, now: datetime | None = None) -> float:
    """Normalize last-push recency to [0, 1]."""
    if not pushed_at:
        return 0.0

    try:
        pushed = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
    except ValueError:
        return 0.5

    reference = now or datetime.now(timezone.utc)
    age_days = max((reference - pushed).days, 0)
    if age_days <= 30:
        return 1.0
    if age_days >= 365:
        return 0.0
    return 1.0 - ((age_days - 30) / (365 - 30))
