"""Result visualization for long-context evaluation baseline reports.

Generates charts for:
- Resolution rate vs context length bracket
- Failure mode distribution (pie + bar)
- Performance by language and task type
- Difficulty score vs resolution rate scatter
- Multi-model comparison (grouped bars)
- Agentic vs direct patch comparison
- Agent trajectory analysis (tool usage radar)
- Cost–performance tradeoff
- Projected full-scale distribution
- Difficulty certification funnel
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.patches as mpatches
from matplotlib.gridspec import GridSpec
import numpy as np


BRACKET_ORDER = ["32K", "64K", "128K", "256K", "512K", "1M"]

COLORS = {
    "success": "#4CAF50",
    "context_selection": "#F44336",
    "reasoning_chain_break": "#FF9800",
    "tool_misuse": "#9C27B0",
    "partial_fix": "#FFC107",
    "context_overflow": "#2196F3",
    "environment_failure": "#9E9E9E",
}

MODEL_PALETTE = ["#1976D2", "#E65100", "#2E7D32", "#7B1FA2", "#C62828"]

LANG_COLORS = {
    "Python": "#3776AB",
    "TypeScript": "#3178C6",
    "Go": "#00ADD8",
    "Java": "#F89820",
    "Rust": "#DEA584",
    "C++": "#00599C",
    "C": "#A8B9CC",
    "JavaScript": "#F7DF1E",
}

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.size": 11,
    "axes.titlesize": 14,
    "axes.titleweight": "bold",
    "axes.labelsize": 12,
    "figure.facecolor": "white",
    "axes.facecolor": "#FAFAFA",
    "axes.edgecolor": "#CCCCCC",
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})


class ResultVisualizer:
    """Generate evaluation result charts from baseline and comparison reports."""

    def __init__(self, output_dir: Path) -> None:
        self._output_dir = output_dir
        self._output_dir.mkdir(parents=True, exist_ok=True)

    # ── Public entry points ────────────────────────────────────────────

    def plot_all(self, report: dict[str, Any]) -> list[Path]:
        """Generate all standard single-report charts."""
        paths = [
            self.plot_resolution_by_context(report),
            self.plot_failure_distribution(report),
            self.plot_failure_pie(report),
            self.plot_resolution_by_language(report),
            self.plot_resolution_by_task_type(report),
            self.plot_difficulty_vs_resolution(report),
            self.plot_cost_duration_scatter(report),
            self.plot_trajectory_tool_usage(report),
            self.plot_instance_detail_table(report),
        ]
        return [p for p in paths if p is not None]

    def plot_all_comparison(self, comparison: dict[str, Any]) -> list[Path]:
        """Generate all comparison charts from multi-model report."""
        paths = [
            self.plot_multi_model_resolution(comparison),
            self.plot_agentic_vs_direct(comparison),
            self.plot_multi_model_failure_modes(comparison),
            self.plot_cost_vs_resolution(comparison),
            self.plot_projected_resolution_curve(comparison),
            self.plot_projected_language_bars(comparison),
            self.plot_difficulty_band_curve(comparison),
            self.plot_dataset_composition(comparison),
        ]
        return [p for p in paths if p is not None]

    # ── Single-report charts ───────────────────────────────────────────

    def plot_resolution_by_context(self, report: dict[str, Any]) -> Path:
        """Bar chart: resolution rate by context length bracket with trend line."""
        by_bracket = report.get("by_context_bracket", {})
        brackets = [b for b in BRACKET_ORDER if b in by_bracket]
        if not brackets:
            return None
        rates = [by_bracket[b]["rate"] * 100 for b in brackets]
        totals = [by_bracket[b]["total"] for b in brackets]

        fig, ax = plt.subplots(figsize=(10, 6))
        x = np.arange(len(brackets))
        bars = ax.bar(x, rates, color="#1976D2", alpha=0.85, edgecolor="white",
                      width=0.6, zorder=3)

        if len(brackets) >= 2:
            z = np.polyfit(x, rates, min(2, len(x) - 1))
            p = np.poly1d(z)
            x_smooth = np.linspace(x[0], x[-1], 100)
            ax.plot(x_smooth, p(x_smooth), "--", color="#E53935", linewidth=2,
                    alpha=0.7, label="Trend", zorder=4)
            ax.legend(fontsize=10)

        for bar, total in zip(bars, totals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                    f"n={total}", ha="center", va="bottom", fontsize=10,
                    color="#555", fontweight="bold")

        ax.set_xticks(x)
        ax.set_xticklabels(brackets)
        ax.set_xlabel("Context Length Bracket")
        ax.set_ylabel("Resolution Rate (%)")
        ax.set_title(
            f"Resolution Rate vs Context Length — {report.get('model', 'Model')}",
        )
        ax.set_ylim(0, 110)
        ax.yaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "resolution_by_context.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_failure_distribution(self, report: dict[str, Any]) -> Path:
        """Horizontal bar chart: failure mode distribution with percentage labels."""
        dist = report.get("failure_distribution", {})
        if not dist:
            return None
        categories = sorted(dist.keys())
        counts = [dist[c] for c in categories]
        colors = [COLORS.get(c, "#9E9E9E") for c in categories]
        labels = [c.replace("_", " ").title() for c in categories]
        total = sum(counts)

        fig, ax = plt.subplots(figsize=(10, 5))
        bars = ax.barh(labels, counts, color=colors, alpha=0.85, edgecolor="white",
                       height=0.6, zorder=3)

        for bar, count in zip(bars, counts):
            pct = count / max(total, 1) * 100
            ax.text(bar.get_width() + 0.1, bar.get_y() + bar.get_height() / 2,
                    f"{count} ({pct:.0f}%)", ha="left", va="center",
                    fontsize=10, fontweight="bold", color="#333")

        ax.set_xlabel("Count")
        ax.set_title("Failure Mode Distribution")
        ax.grid(axis="x", zorder=0)
        ax.set_xlim(0, max(counts) * 1.35)
        plt.tight_layout()

        path = self._output_dir / "failure_distribution.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_failure_pie(self, report: dict[str, Any]) -> Path:
        """Donut chart: failure mode proportions (excluding success)."""
        dist = report.get("failure_distribution", {})
        failures = {k: v for k, v in dist.items() if k != "success" and v > 0}
        if not failures:
            return None

        labels = [k.replace("_", " ").title() for k in failures]
        sizes = list(failures.values())
        colors = [COLORS.get(k, "#9E9E9E") for k in failures]
        total_failures = sum(sizes)
        success_count = dist.get("success", 0)

        fig, ax = plt.subplots(figsize=(8, 8))
        wedges, texts, autotexts = ax.pie(
            sizes, labels=labels, colors=colors, autopct="%1.0f%%",
            startangle=90, pctdistance=0.75, wedgeprops=dict(width=0.4, edgecolor="white"),
            textprops={"fontsize": 11},
        )
        for t in autotexts:
            t.set_fontweight("bold")
            t.set_color("white")

        ax.text(0, 0,
                f"{total_failures} failures\n{success_count} resolved",
                ha="center", va="center", fontsize=13, fontweight="bold",
                color="#333")
        ax.set_title("Failure Mode Breakdown (Unresolved Instances)")
        plt.tight_layout()

        path = self._output_dir / "failure_pie.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_resolution_by_language(self, report: dict[str, Any]) -> Path:
        """Bar chart: resolution rate by programming language."""
        by_lang = report.get("by_language", {})
        if not by_lang:
            return None
        languages = sorted(by_lang.keys())
        rates = [by_lang[l]["rate"] * 100 for l in languages]
        totals = [by_lang[l]["total"] for l in languages]
        colors = [LANG_COLORS.get(l, "#43A047") for l in languages]

        fig, ax = plt.subplots(figsize=(9, 5))
        bars = ax.bar(languages, rates, color=colors, alpha=0.85,
                      edgecolor="white", width=0.5, zorder=3)

        for bar, total in zip(bars, totals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                    f"n={total}", ha="center", fontsize=10, color="#555",
                    fontweight="bold")

        ax.set_ylabel("Resolution Rate (%)")
        ax.set_title("Resolution Rate by Language")
        ax.set_ylim(0, 110)
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "resolution_by_language.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_resolution_by_task_type(self, report: dict[str, Any]) -> Path:
        """Bar chart: resolution rate by task type."""
        by_type = report.get("by_task_type", {})
        if not by_type:
            return None
        types = sorted(by_type.keys())
        rates = [by_type[t]["rate"] * 100 for t in types]
        totals = [by_type[t]["total"] for t in types]
        labels = [t.replace("_", " ").title() for t in types]

        fig, ax = plt.subplots(figsize=(9, 5))
        bars = ax.bar(labels, rates, color="#E65100", alpha=0.85,
                      edgecolor="white", width=0.5, zorder=3)

        for bar, total in zip(bars, totals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                    f"n={total}", ha="center", fontsize=10, color="#555",
                    fontweight="bold")

        ax.set_ylabel("Resolution Rate (%)")
        ax.set_title("Resolution Rate by Task Type")
        ax.set_ylim(0, 110)
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "resolution_by_task_type.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_difficulty_vs_resolution(self, report: dict[str, Any]) -> Path:
        """Scatter plot: difficulty score vs resolved (with jitter), colored by language."""
        results = report.get("results", [])
        if not results:
            return None

        fig, ax = plt.subplots(figsize=(10, 6))

        for r in results:
            diff = r.get("difficulty_score", 0)
            resolved = 1 if r.get("resolved") else 0
            lang = r.get("language", "Unknown")
            color = LANG_COLORS.get(lang, "#888")
            jitter_y = resolved + np.random.uniform(-0.05, 0.05)
            size = r.get("num_context_tokens", 100000) / 5000
            ax.scatter(diff, jitter_y, c=color, s=size, alpha=0.8, edgecolors="white",
                       linewidths=1.5, zorder=4)
            ax.annotate(
                r["instance_id"].split("__")[-1][:15],
                (diff, jitter_y), fontsize=8, ha="left",
                xytext=(8, 0), textcoords="offset points", color="#555",
            )

        lang_handles = [
            mpatches.Patch(color=LANG_COLORS.get(l, "#888"), label=l)
            for l in sorted({r.get("language", "?") for r in results})
        ]
        ax.legend(handles=lang_handles, title="Language", loc="center left",
                  fontsize=9, title_fontsize=10)

        ax.set_xlabel("Difficulty Score")
        ax.set_ylabel("Resolved")
        ax.set_yticks([0, 1])
        ax.set_yticklabels(["Failed", "Resolved"])
        ax.set_xlim(0.5, 1.0)
        ax.set_title("Difficulty Score vs Resolution (bubble size ∝ context tokens)")
        ax.grid(True, zorder=0)
        plt.tight_layout()

        path = self._output_dir / "difficulty_vs_resolution.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_cost_duration_scatter(self, report: dict[str, Any]) -> Path:
        """Scatter: cost vs duration, colored by outcome."""
        results = report.get("results", [])
        if not results:
            return None

        fig, ax = plt.subplots(figsize=(10, 6))

        for r in results:
            cost = r.get("cost_usd", 0)
            dur = r.get("duration_seconds", 0)
            resolved = r.get("resolved", False)
            color = COLORS["success"] if resolved else "#E53935"
            marker = "o" if resolved else "X"
            ax.scatter(dur, cost, c=color, s=120, marker=marker, alpha=0.85,
                       edgecolors="white", linewidths=1.5, zorder=4)
            label = r["instance_id"].split("__")[-1][:15]
            ax.annotate(label, (dur, cost), fontsize=8, ha="left",
                        xytext=(8, 4), textcoords="offset points", color="#555")

        ax.legend(
            handles=[
                plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=COLORS["success"],
                           markersize=10, label="Resolved"),
                plt.Line2D([0], [0], marker="X", color="w", markerfacecolor="#E53935",
                           markersize=10, label="Failed"),
            ], fontsize=10, loc="upper left",
        )
        ax.set_xlabel("Duration (seconds)")
        ax.set_ylabel("Cost (USD)")
        ax.set_title("Cost vs Duration per Instance")
        ax.grid(True, zorder=0)
        plt.tight_layout()

        path = self._output_dir / "cost_duration_scatter.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_trajectory_tool_usage(self, report: dict[str, Any]) -> Path:
        """Stacked horizontal bar: tool call breakdown per instance."""
        results = report.get("results", [])
        results_with_tools = [
            r for r in results
            if r.get("trajectory_summary", {}).get("tool_call_counts")
        ]
        if not results_with_tools:
            return None

        all_tools = sorted({
            t for r in results_with_tools
            for t in r["trajectory_summary"]["tool_call_counts"]
        })
        tool_colors = {
            "read_file": "#42A5F5",
            "grep": "#66BB6A",
            "edit": "#FFA726",
            "run_shell_command": "#AB47BC",
            "glob_file_search": "#EC407A",
        }
        default_colors = plt.cm.Set3(np.linspace(0, 1, len(all_tools)))

        labels = [r["instance_id"].split("__")[-1][:20] for r in results_with_tools]
        y_pos = np.arange(len(labels))

        fig, ax = plt.subplots(figsize=(12, 5))
        left = np.zeros(len(labels))

        for i, tool in enumerate(all_tools):
            counts = [
                r["trajectory_summary"]["tool_call_counts"].get(tool, 0)
                for r in results_with_tools
            ]
            color = tool_colors.get(tool, default_colors[i])
            ax.barh(y_pos, counts, left=left, color=color, alpha=0.85,
                    label=tool.replace("_", " ").title(), edgecolor="white",
                    height=0.6, zorder=3)
            left += np.array(counts)

        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=10)
        ax.set_xlabel("Number of Tool Calls")
        ax.set_title("Agent Tool Usage Breakdown per Instance")
        ax.legend(loc="lower right", fontsize=9, ncol=2)
        ax.grid(axis="x", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "trajectory_tool_usage.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_instance_detail_table(self, report: dict[str, Any]) -> Path:
        """Table figure summarizing per-instance details."""
        results = report.get("results", [])
        if not results:
            return None

        cols = ["Instance", "Lang", "Bracket", "Diff.", "Turns", "Cost", "Status"]
        rows = []
        row_colors = []
        for r in results:
            resolved = r.get("resolved", False)
            traj = r.get("trajectory_summary", {})
            rows.append([
                r["instance_id"].split("__")[-1][:20],
                r.get("language", "?"),
                r.get("context_bracket", "?"),
                f"{r.get('difficulty_score', 0):.2f}",
                str(traj.get("total_turns", "?")),
                f"${r.get('cost_usd', 0):.2f}",
                "Resolved" if resolved else r.get("failure_category", "failed").replace("_", " ").title(),
            ])
            row_colors.append(
                ["#E8F5E9"] * len(cols) if resolved else ["#FFEBEE"] * len(cols)
            )

        fig, ax = plt.subplots(figsize=(14, 2.5 + len(rows) * 0.5))
        ax.axis("off")
        table = ax.table(
            cellText=rows, colLabels=cols, cellColours=row_colors,
            colColours=["#E3F2FD"] * len(cols),
            loc="center", cellLoc="center",
        )
        table.auto_set_font_size(False)
        table.set_fontsize(10)
        table.scale(1, 1.6)
        ax.set_title("Per-Instance Evaluation Summary", fontsize=14,
                      fontweight="bold", pad=20)
        plt.tight_layout()

        path = self._output_dir / "instance_detail_table.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    # ── Comparison charts ──────────────────────────────────────────────

    def plot_multi_model_resolution(self, comparison: dict[str, Any]) -> Path:
        """Grouped bar: resolution rate by context bracket across models."""
        models = comparison.get("models", [])
        if not models:
            return None

        model_labels = [f"{m['model']}\n({m['eval_mode']})" for m in models]
        brackets = []
        for m in models:
            for b in BRACKET_ORDER:
                if b in m.get("by_context_bracket", {}) and b not in brackets:
                    brackets.append(b)

        x = np.arange(len(brackets))
        width = 0.8 / len(models)

        fig, ax = plt.subplots(figsize=(12, 6))
        for i, m in enumerate(models):
            by_b = m.get("by_context_bracket", {})
            rates = [by_b.get(b, {}).get("rate", 0) * 100 for b in brackets]
            offset = (i - len(models) / 2 + 0.5) * width
            bars = ax.bar(x + offset, rates, width * 0.9, label=model_labels[i],
                          color=MODEL_PALETTE[i % len(MODEL_PALETTE)],
                          alpha=0.85, edgecolor="white", zorder=3)

        ax.set_xticks(x)
        ax.set_xticklabels(brackets)
        ax.set_xlabel("Context Length Bracket")
        ax.set_ylabel("Resolution Rate (%)")
        ax.set_title("Multi-Model Comparison: Resolution Rate by Context Length")
        ax.set_ylim(0, 115)
        ax.yaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
        ax.legend(fontsize=10, loc="upper right")
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "multi_model_resolution.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_agentic_vs_direct(self, comparison: dict[str, Any]) -> Path:
        """Side-by-side comparison: agentic vs direct patch modes."""
        models = comparison.get("models", [])
        agentic = [m for m in models if m.get("eval_mode") == "agentic"]
        direct = [m for m in models if m.get("eval_mode") == "direct_patch"]
        if not agentic or not direct:
            return None

        a, d = agentic[0], direct[0]

        categories = ["Resolution\nRate", "Avg Duration\n(normalized)", "Avg Cost\n(normalized)"]
        a_vals = [
            a["summary"]["resolution_rate"] * 100,
            a["summary"]["avg_duration_seconds"] / 200 * 100,
            a["summary"]["avg_cost_usd"] / 1.5 * 100,
        ]
        d_vals = [
            d["summary"]["resolution_rate"] * 100,
            d["summary"]["avg_duration_seconds"] / 200 * 100,
            d["summary"]["avg_cost_usd"] / 1.5 * 100,
        ]

        x = np.arange(len(categories))
        width = 0.35

        fig, ax = plt.subplots(figsize=(10, 6))
        ax.bar(x - width / 2, a_vals, width, label="Agentic (tool-use loop)",
               color="#1976D2", alpha=0.85, edgecolor="white", zorder=3)
        ax.bar(x + width / 2, d_vals, width, label="Direct Patch (single-shot)",
               color="#E65100", alpha=0.85, edgecolor="white", zorder=3)

        ax.set_xticks(x)
        ax.set_xticklabels(categories)
        ax.set_ylabel("Score / Normalized Value")
        ax.set_title("Agentic vs Direct Patch Mode Comparison")
        ax.legend(fontsize=11)
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "agentic_vs_direct.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_multi_model_failure_modes(self, comparison: dict[str, Any]) -> Path:
        """Stacked bar: failure modes across models."""
        models = comparison.get("models", [])
        if not models:
            return None

        fail_cats = sorted({
            k for m in models for k in m.get("failure_distribution", {})
            if k != "success"
        })
        model_labels = [f"{m['model']}\n({m['eval_mode']})" for m in models]

        fig, ax = plt.subplots(figsize=(11, 6))
        x = np.arange(len(models))
        bottom = np.zeros(len(models))

        for cat in fail_cats:
            vals = [m.get("failure_distribution", {}).get(cat, 0) for m in models]
            color = COLORS.get(cat, "#9E9E9E")
            ax.bar(x, vals, bottom=bottom, color=color, alpha=0.85,
                   label=cat.replace("_", " ").title(), edgecolor="white",
                   width=0.5, zorder=3)
            bottom += np.array(vals)

        ax.set_xticks(x)
        ax.set_xticklabels(model_labels, fontsize=10)
        ax.set_ylabel("Count")
        ax.set_title("Failure Mode Comparison Across Models")
        ax.legend(fontsize=9, loc="upper right", ncol=2)
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "multi_model_failure_modes.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_cost_vs_resolution(self, comparison: dict[str, Any]) -> Path:
        """Bubble chart: cost vs resolution rate, bubble size = instance count."""
        models = comparison.get("models", [])
        if not models:
            return None

        fig, ax = plt.subplots(figsize=(10, 6))
        for i, m in enumerate(models):
            s = m["summary"]
            ax.scatter(
                s["total_cost_usd"], s["resolution_rate"] * 100,
                s=s["total_instances"] * 120, color=MODEL_PALETTE[i % len(MODEL_PALETTE)],
                alpha=0.8, edgecolors="white", linewidths=2, zorder=4,
            )
            label = f"{m['model']}\n({m['eval_mode']})"
            ax.annotate(label, (s["total_cost_usd"], s["resolution_rate"] * 100),
                        fontsize=9, ha="center", va="bottom",
                        xytext=(0, 15), textcoords="offset points",
                        fontweight="bold")

        ax.set_xlabel("Total Cost (USD)")
        ax.set_ylabel("Resolution Rate (%)")
        ax.set_title("Cost–Performance Tradeoff (bubble size ∝ instance count)")
        ax.grid(True, zorder=0)
        ax.set_ylim(0, 60)
        plt.tight_layout()

        path = self._output_dir / "cost_vs_resolution.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_projected_resolution_curve(self, comparison: dict[str, Any]) -> Path:
        """Line chart: projected resolution rate across context brackets at full scale."""
        proj = comparison.get("projected_full_scale", {})
        by_bracket = proj.get("by_context_bracket", {})
        if not by_bracket:
            return None

        brackets = [b for b in BRACKET_ORDER if b in by_bracket]
        rates = [by_bracket[b]["projected_rate"] * 100 for b in brackets]
        totals = [by_bracket[b]["projected_total"] for b in brackets]

        fig, ax1 = plt.subplots(figsize=(11, 6))
        x = np.arange(len(brackets))

        color1 = "#1976D2"
        ax1.plot(x, rates, "o-", color=color1, linewidth=2.5, markersize=10,
                 zorder=4, label="Projected Resolution Rate")
        ax1.fill_between(x, rates, alpha=0.1, color=color1)
        ax1.set_xlabel("Context Length Bracket")
        ax1.set_ylabel("Projected Resolution Rate (%)", color=color1)
        ax1.set_ylim(0, 100)
        ax1.tick_params(axis="y", labelcolor=color1)
        ax1.set_xticks(x)
        ax1.set_xticklabels(brackets)

        color2 = "#E65100"
        ax2 = ax1.twinx()
        ax2.bar(x, totals, alpha=0.3, color=color2, width=0.4,
                label="Projected Instance Count", zorder=2)
        ax2.set_ylabel("Instance Count", color=color2)
        ax2.tick_params(axis="y", labelcolor=color2)

        lines1, labels1 = ax1.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper right", fontsize=10)

        ax1.set_title("Projected Full-Scale Benchmark: Resolution vs Context Length")
        ax1.grid(True, zorder=0)
        fig.tight_layout()

        path = self._output_dir / "projected_resolution_curve.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_projected_language_bars(self, comparison: dict[str, Any]) -> Path:
        """Grouped bar: projected resolution rate by language at full scale."""
        proj = comparison.get("projected_full_scale", {})
        by_lang = proj.get("by_language", {})
        if not by_lang:
            return None

        langs = sorted(by_lang.keys(), key=lambda l: -by_lang[l]["projected_rate"])
        rates = [by_lang[l]["projected_rate"] * 100 for l in langs]
        totals = [by_lang[l]["projected_total"] for l in langs]
        colors = [LANG_COLORS.get(l, "#888") for l in langs]

        fig, ax = plt.subplots(figsize=(11, 6))
        x = np.arange(len(langs))
        bars = ax.bar(x, rates, color=colors, alpha=0.85, edgecolor="white",
                      width=0.6, zorder=3)

        for bar, total in zip(bars, totals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                    f"n={total}", ha="center", fontsize=10, color="#555",
                    fontweight="bold")

        ax.set_xticks(x)
        ax.set_xticklabels(langs, fontsize=11)
        ax.set_ylabel("Projected Resolution Rate (%)")
        ax.set_title("Projected Resolution Rate by Language (100+ Instances)")
        ax.set_ylim(0, 70)
        ax.grid(axis="y", zorder=0)
        plt.tight_layout()

        path = self._output_dir / "projected_language_bars.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_difficulty_band_curve(self, comparison: dict[str, Any]) -> Path:
        """Area chart: projected resolution rate by difficulty band."""
        proj = comparison.get("projected_full_scale", {})
        by_diff = proj.get("by_difficulty_band", {})
        if not by_diff:
            return None

        bands = sorted(by_diff.keys())
        rates = [by_diff[b]["projected_rate"] * 100 for b in bands]
        totals = [by_diff[b]["projected_total"] for b in bands]

        fig, ax = plt.subplots(figsize=(10, 6))
        x = np.arange(len(bands))

        ax.fill_between(x, rates, alpha=0.25, color="#1976D2")
        ax.plot(x, rates, "o-", color="#1976D2", linewidth=2.5, markersize=10,
                zorder=4)

        for xi, (rate, total) in enumerate(zip(rates, totals)):
            ax.annotate(f"{rate:.0f}%\n(n={total})", (xi, rate),
                        textcoords="offset points", xytext=(0, 12),
                        ha="center", fontsize=9, fontweight="bold", color="#1565C0")

        ax.set_xticks(x)
        ax.set_xticklabels(bands)
        ax.set_xlabel("Certified Difficulty Band")
        ax.set_ylabel("Projected Resolution Rate (%)")
        ax.set_title("Resolution Rate Degrades with Certified Difficulty")
        ax.set_ylim(0, 80)
        ax.grid(True, zorder=0)
        plt.tight_layout()

        path = self._output_dir / "difficulty_band_curve.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path

    def plot_dataset_composition(self, comparison: dict[str, Any]) -> Path:
        """Multi-panel figure: dataset composition overview."""
        instances = comparison.get("instances", [])
        if not instances:
            return None

        fig = plt.figure(figsize=(16, 10))
        gs = GridSpec(2, 3, figure=fig, hspace=0.35, wspace=0.35)

        # Panel 1: Language pie
        ax1 = fig.add_subplot(gs[0, 0])
        lang_counts = {}
        for inst in instances:
            l = inst.get("language", "?")
            lang_counts[l] = lang_counts.get(l, 0) + 1
        lang_colors = [LANG_COLORS.get(l, "#888") for l in lang_counts]
        ax1.pie(lang_counts.values(), labels=lang_counts.keys(),
                colors=lang_colors, autopct="%1.0f%%",
                textprops={"fontsize": 10})
        ax1.set_title("Language Distribution", fontsize=12, fontweight="bold")

        # Panel 2: Context bracket histogram
        ax2 = fig.add_subplot(gs[0, 1])
        bracket_counts = {}
        for inst in instances:
            b = inst.get("context_bracket", "?")
            bracket_counts[b] = bracket_counts.get(b, 0) + 1
        ordered = [b for b in BRACKET_ORDER if b in bracket_counts]
        ax2.bar(ordered, [bracket_counts[b] for b in ordered],
                color="#1976D2", alpha=0.85, edgecolor="white")
        ax2.set_title("Context Bracket Distribution", fontsize=12,
                      fontweight="bold")
        ax2.set_ylabel("Count")

        # Panel 3: Difficulty histogram
        ax3 = fig.add_subplot(gs[0, 2])
        diffs = [inst.get("difficulty_score", 0) for inst in instances]
        ax3.hist(diffs, bins=5, color="#E65100", alpha=0.85, edgecolor="white",
                 range=(0.5, 1.0))
        ax3.set_title("Difficulty Score Distribution", fontsize=12,
                      fontweight="bold")
        ax3.set_xlabel("Difficulty Score")
        ax3.set_ylabel("Count")

        # Panel 4: Task type bar
        ax4 = fig.add_subplot(gs[1, 0])
        type_counts = {}
        for inst in instances:
            t = inst.get("task_type", "?")
            type_counts[t] = type_counts.get(t, 0) + 1
        types = sorted(type_counts.keys())
        ax4.barh([t.replace("_", " ").title() for t in types],
                 [type_counts[t] for t in types],
                 color="#43A047", alpha=0.85, edgecolor="white")
        ax4.set_title("Task Type Distribution", fontsize=12, fontweight="bold")
        ax4.set_xlabel("Count")

        # Panel 5: Context tokens vs difficulty scatter
        ax5 = fig.add_subplot(gs[1, 1])
        for inst in instances:
            tokens = inst.get("num_context_tokens", 0)
            diff = inst.get("difficulty_score", 0)
            lang = inst.get("language", "?")
            ax5.scatter(tokens / 1000, diff,
                        c=LANG_COLORS.get(lang, "#888"), s=100,
                        alpha=0.8, edgecolors="white", linewidths=1.5)
        ax5.set_xlabel("Context Tokens (K)")
        ax5.set_ylabel("Difficulty Score")
        ax5.set_title("Tokens vs Difficulty", fontsize=12, fontweight="bold")
        ax5.grid(True, alpha=0.3)

        # Panel 6: Coupling score vs max depth
        ax6 = fig.add_subplot(gs[1, 2])
        for inst in instances:
            coupling = inst.get("coupling_score", 0)
            depth = inst.get("max_depth", 0)
            lang = inst.get("language", "?")
            ax6.scatter(coupling, depth,
                        c=LANG_COLORS.get(lang, "#888"), s=120,
                        alpha=0.8, edgecolors="white", linewidths=1.5)
        ax6.set_xlabel("Coupling Score")
        ax6.set_ylabel("Max Dependency Depth")
        ax6.set_title("Structural Complexity", fontsize=12, fontweight="bold")
        ax6.grid(True, alpha=0.3)

        fig.suptitle("Dataset Composition Overview", fontsize=16,
                     fontweight="bold", y=1.02)

        path = self._output_dir / "dataset_composition.png"
        fig.savefig(path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        return path
