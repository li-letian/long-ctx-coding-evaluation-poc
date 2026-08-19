#!/usr/bin/env python3
"""Aggregate final-dataset + probe statistics into a JSON payload for final_dashboard.html.

Reads:
  data/ahlhbench_final/tasks.jsonl        (13,616 instances, difficulty certificate per task)
  data/llm_probe_results_opportunistic.json (1,994 probe entries)
  data/ahlhbench_curated_100/tasks.jsonl  (final curated 100)

Writes:
  docs/final_dashboard_data.json
"""
import json
import random
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UNIFORM_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
BRACKETS = ["32K", "64K", "128K", "256K", "512K", "1M"]

FINAL = ROOT / "data/ahlhbench_final/tasks.jsonl"
PROBE = ROOT / "data/llm_probe_results_opportunistic.json"
CURATED = ROOT / "data/ahlhbench_curated_100/tasks.jsonl"
OUT = ROOT / "docs/final_dashboard_data.json"


def load_final():
    tasks = {}
    with open(FINAL) as f:
        for line in f:
            t = json.loads(line)
            d = t.get("difficulty", {})
            tasks[t["instance_id"]] = {
                "id": t["instance_id"],
                "repo": t.get("repo", ""),
                "source": t.get("source", "unknown"),
                "language": (t.get("language") or "unknown").lower(),
                "task_type": t.get("task_type", "unknown"),
                "bracket": t.get("context_bracket", "32K"),
                "tokens": t.get("num_context_tokens", 0),
                "gd": d.get("graph_distance", -1),
                "ca": d.get("afferent_coupling", 0),
                "ce": d.get("efferent_coupling", 0),
                "entropy": d.get("change_entropy", 0.0),
                "files": d.get("files_touched", 0),
                "composite": d.get("composite_score", 0),
            }
    return tasks


def hist_bins(values, thresholds):
    labels = [f"< {thresholds[0]}"] + [f"{thresholds[i]} – {thresholds[i+1]}" for i in range(len(thresholds) - 1)] + [f"≥ {thresholds[-1]}"]
    counts = [0] * len(labels)
    for v in values:
        for i, th in enumerate(thresholds):
            if v < th:
                counts[i] += 1
                break
        else:
            counts[-1] += 1
    return {"labels": labels, "counts": counts}


def top_with_other(counter, n=12):
    items = counter.most_common()
    if len(items) <= n:
        return {"labels": [k for k, _ in items], "counts": [v for _, v in items]}
    top = items[:n]
    rest = sum(v for _, v in items[n:])
    return {"labels": [k for k, _ in top] + ["other"], "counts": [v for _, v in top] + [rest]}


def main():
    tasks = load_final()
    quality = [t for t in tasks.values() if t["composite"] >= 4]
    print(f"final: {len(tasks)} total, {len(quality)} quality")

    full_lang = Counter(t["language"] for t in tasks.values())
    qual_lang = Counter(t["language"] for t in quality)
    full_src = Counter(t["source"] for t in tasks.values())
    qual_src = Counter(t["source"] for t in quality)
    full_type = Counter(t["task_type"] for t in tasks.values())
    qual_type = Counter(t["task_type"] for t in quality)
    full_br = Counter(t["bracket"] for t in tasks.values())
    qual_br = Counter(t["bracket"] for t in quality)

    gd_hist = Counter(str(t["gd"]) for t in quality)
    ent_bins = hist_bins([t["entropy"] for t in quality], [0.5, 1.0, 1.5, 2.0])
    comp_hist = Counter(str(t["composite"]) for t in tasks.values())

    # coupling scatter: all curated ids + deterministic sample of quality pool
    rng = random.Random(42)
    sample = rng.sample(quality, min(1500, len(quality)))
    coupling_sample = [[t["ca"], t["ce"]] for t in sample]

    # ---- probe ----
    probe = json.load(open(PROBE))
    by_model = {}
    attempts = errors = 0
    for e in probe:
        m = e["model"]
        by_model.setdefault(m, {"n": 0, "hard": 0})
        by_model[m]["n"] += 1
        by_model[m]["hard"] += 1 if e["hard"] else 0
        for p in e["probes"]:
            attempts += 1
            if p.get("error"):
                errors += 1
    models = [{"model": m, "n": v["n"], "hard": v["hard"], "hard_rate": round(v["hard"] / v["n"], 3)}
              for m, v in sorted(by_model.items(), key=lambda kv: -kv[1]["n"])]

    uni = [e for e in probe if e["model"] == UNIFORM_MODEL]
    uni_hard = sum(1 for e in uni if e["hard"])
    solved_dist = Counter(str(e["solved_count"]) for e in uni)
    all_or_none = sum(1 for e in uni if e["solved_count"] in (0, 3))

    # locate-but-not-fix: attempts with a hit but unsolved (uniform model, no error)
    loc_att = loc_hit = loc_hit_unsolved = 0
    for e in uni:
        for p in e["probes"]:
            if p.get("error"):
                continue
            loc_att += 1
            hit = len(p.get("exact_hits") or []) > 0 or len(p.get("fuzzy_hits") or []) > 0
            if hit:
                loc_hit += 1
                if not p.get("solved"):
                    loc_hit_unsolved += 1

    def rate_by(keyfn, order=None):
        agg = {}
        for e in uni:
            t = tasks.get(e["instance_id"])
            if not t:
                continue
            k = keyfn(t)
            agg.setdefault(k, [0, 0])
            agg[k][0] += 1
            agg[k][1] += 1 if e["hard"] else 0
        keys = order or sorted(agg.keys())
        return [{"key": k, "n": agg[k][0], "hard_rate": round(agg[k][1] / agg[k][0], 3)}
                for k in keys if k in agg]

    comp_band = lambda t: "0–3" if t["composite"] <= 3 else ("4–7" if t["composite"] <= 7 else "8+")
    by_composite = rate_by(comp_band, ["0–3", "4–7", "8+"])
    by_gd = rate_by(lambda t: str(min(t["gd"], 4)) + ("+" if t["gd"] >= 4 else ""), ["0", "1", "2", "3", "4+"])
    by_bracket = rate_by(lambda t: t["bracket"], BRACKETS)
    by_type = rate_by(lambda t: t["task_type"])

    # ---- curated 100 ----
    probe_by_id = {e["instance_id"]: e for e in uni}
    curated = []
    with open(CURATED) as f:
        for line in f:
            t = json.loads(line)
            d = t.get("difficulty", {})
            pe = probe_by_id.get(t["instance_id"], {})
            curated.append({
                "id": t["instance_id"], "repo": t.get("repo", ""), "source": t.get("source", ""),
                "language": (t.get("language") or "unknown").lower(), "task_type": t.get("task_type", ""),
                "bracket": t.get("context_bracket", ""), "tokens": t.get("num_context_tokens", 0),
                "gd": d.get("graph_distance", -1), "ca": d.get("afferent_coupling", 0),
                "ce": d.get("efferent_coupling", 0), "entropy": round(d.get("change_entropy", 0.0), 2),
                "files": d.get("files_touched", 0), "composite": d.get("composite_score", 0),
                "probe_solved": pe.get("solved_count", None), "probe_n": pe.get("num_probes", None),
                "has_test_patch": bool(t.get("test_patch")), "has_patch": bool(t.get("patch")),
            })
    cur_src = Counter(t["source"] for t in curated)
    cur_lang = Counter(t["language"] for t in curated)
    cur_type = Counter(t["task_type"] for t in curated)
    cur_br = Counter(t["bracket"] for t in curated)
    cur_comp = Counter(str(t["composite"]) for t in curated)
    cur_gd = Counter(str(t["gd"]) for t in curated)

    # ---- sources table (all 35) ----
    probe_by_id_all = {e["instance_id"]: e for e in probe}
    per_src_probed = Counter()
    per_src_hard = Counter()
    for e in probe:
        t = tasks.get(e["instance_id"])
        if t:
            per_src_probed[t["source"]] += 1
            if e["hard"]:
                per_src_hard[t["source"]] += 1
    sources_table = [
        {"source": s, "total": full_src[s], "quality": qual_src.get(s, 0),
         "quality_rate": round(qual_src.get(s, 0) / full_src[s], 3),
         "probed": per_src_probed.get(s, 0), "probe_hard": per_src_hard.get(s, 0)}
        for s, _ in full_src.most_common()
    ]

    # ---- language families (nested doughnut) ----
    FAMILY = {
        "python": "Python", "ruby": "Ruby/PHP/etc.", "php": "Ruby/PHP/etc.", "lua": "Ruby/PHP/etc.",
        "shell": "Ruby/PHP/etc.", "sql": "Ruby/PHP/etc.",
        "javascript": "JS/TS", "typescript": "JS/TS", "civet": "JS/TS",
        "c": "C/C++", "c++": "C/C++",
        "rust": "Rust/Go", "go": "Rust/Go", "zig": "Rust/Go",
        "java": "JVM", "kotlin": "JVM", "scala": "JVM", "clojure": "JVM",
        "haskell": "Functional", "ocaml": "Functional", "reason": "Functional",
        "elixir": "Functional", "erlang": "Functional",
        "c#": "C#/Mobile", "swift": "C#/Mobile", "dart": "C#/Mobile",
    }
    fam_lang = {}
    for lang, n in full_lang.items():
        fam = FAMILY.get(lang, "Other")
        fam_lang.setdefault(fam, Counter())[lang] += n
    families = sorted(fam_lang.keys(), key=lambda f: -sum(fam_lang[f].values()))
    lang_inner = {"labels": families, "counts": [sum(fam_lang[f].values()) for f in families]}
    lang_outer_labels, lang_outer_counts, lang_outer_fam = [], [], []
    for f in families:
        for lang, n in fam_lang[f].most_common():
            lang_outer_labels.append(lang)
            lang_outer_counts.append(n)
            lang_outer_fam.append(f)

    # ---- bubble landscape: tokens x composite, size = files, color = probe status ----
    uni_status = {}
    for e in uni:
        uni_status[e["instance_id"]] = 1 if e["hard"] else 0
    bubble_pool = rng.sample(quality, min(800, len(quality)))
    bubble = []
    for t in bubble_pool:
        st = uni_status.get(t["id"])
        bubble.append({"x": t["tokens"], "y": t["composite"], "r": max(2, min(14, t["files"] ** 0.5 * 2.5)),
                       "s": -1 if st is None else st})
    bubble_cur = [{"x": t["tokens"], "y": t["composite"], "r": 6, "s": 2} for t in curated]

    # ---- entropy quartiles by task type (quality pool) ----
    def quartiles(vals):
        vals = sorted(vals)
        n = len(vals)
        def q(p):
            i = p * (n - 1)
            lo, hi = int(i), min(int(i) + 1, n - 1)
            return vals[lo] + (vals[hi] - vals[lo]) * (i - lo)
        return [round(q(0.05), 2), round(q(0.25), 2), round(q(0.5), 2), round(q(0.75), 2), round(q(0.95), 2)]
    type_order = [k for k, _ in qual_type.most_common()]
    type_quart = []
    for ty in type_order:
        vals = [t["entropy"] for t in quality if t["task_type"] == ty]
        type_quart.append({"type": ty, "n": len(vals), "q": quartiles(vals)})

    # ---- dose response: hard rate per composite score (uniform probes) ----
    per_score = {}
    for e in uni:
        t = tasks.get(e["instance_id"])
        if not t:
            continue
        s = min(t["composite"], 13)
        per_score.setdefault(s, [0, 0])
        per_score[s][0] += 1
        per_score[s][1] += 1 if e["hard"] else 0
    dose = [{"score": s, "n": v[0], "hard_rate": round(v[1] / v[0], 3)}
            for s, v in sorted(per_score.items()) if v[0] >= 5]

    # ---- radar profile: curated vs quality pool ----
    import math
    def profile(rows):
        n = len(rows)
        return [
            round(sum(min(t["gd"], 5) / 5 for t in rows) / n, 3),
            round(sum(min(math.log1p(t["ca"] + t["ce"]) / math.log1p(300), 1) for t in rows) / n, 3),
            round(sum(min(t["entropy"] / 4.5, 1) for t in rows) / n, 3),
            round(sum(min(t["files"] / 60, 1) for t in rows) / n, 3),
            round(sum(min(math.log10(max(t["tokens"], 10)) / 6.2, 1) for t in rows) / n, 3),
        ]
    radar = {"axes": ["Graph depth (D/5)", "Coupling (log)", "Entropy (H/4.5)", "Files (/60)", "Context (log10 tok)"],
             "curated": profile(curated), "quality": profile(quality)}

    # ---- stacked source x task type (top 8 sources by quality) ----
    top8 = [s for s, _ in qual_src.most_common(8)]
    stacked = {"sources": top8, "types": type_order,
               "data": {ty: [sum(1 for t in quality if t["source"] == s and t["task_type"] == ty)
                             for s in top8] for ty in type_order}}

    # ---- case studies ----
    CASE_IDS = ["musescore__MuseScore-28647", "pinterest__ktlint-1944",
                "swe_marathon__biofabric-rust-rewrite",
                "beyongswe__koxudaxi_datamodel-code-generator_pr1391"]
    import re
    def first_title(ps, iid):
        for ln in (ps or "").splitlines():
            ln = ln.strip().lstrip("#").strip()
            if ln and ln != iid and not ln.startswith(iid):
                return ln[:140]
        return ""
    def clean_excerpt(txt, n):
        txt = re.sub(r"\s+", " ", (txt or "")).strip()
        return txt[:n] + ("…" if len(txt) > n else "")
    def issue_excerpt(ps, iid, n):
        lines = []
        for ln in (ps or "").splitlines():
            s = ln.strip().lstrip("#").strip()
            if not s or s == iid or s.startswith(iid):
                continue
            lines.append(ln)
        return clean_excerpt(" ".join(lines), n)
    full_by_id = {}
    with open(CURATED) as f:
        for line in f:
            t = json.loads(line)
            if t["instance_id"] in CASE_IDS:
                full_by_id[t["instance_id"]] = t
    cases = []
    for cid in CASE_IDS:
        t = full_by_id[cid]
        d = t["difficulty"]
        pf = re.findall(r"diff --git a/(\S+)", t.get("patch") or "")
        tf = re.findall(r"diff --git a/(\S+)", t.get("test_patch") or "")
        pe = probe_by_id.get(cid)
        pinfo = None
        if pe:
            best = max(pe["probes"], key=lambda p: len(p.get("predicted_files") or []))
            pinfo = {"solved": pe["solved_count"], "n": pe["num_probes"],
                     "gold": (best.get("gold_files") or [])[:6],
                     "predicted": (best.get("predicted_files") or [])[:6],
                     "response": clean_excerpt(best.get("response") or "", 480)}
        cases.append({
            "id": cid, "repo": t.get("repo", ""), "source": t["source"],
            "language": t["language"], "task_type": t["task_type"], "bracket": t["context_bracket"],
            "tokens": t.get("num_context_tokens", 0),
            "composite": d["composite_score"], "gd": d["graph_distance"],
            "ca": d["afferent_coupling"], "ce": d["efferent_coupling"],
            "entropy": round(d["change_entropy"], 2), "files": d["files_touched"],
            "title": first_title(t.get("problem_statement"), t["instance_id"]),
            "issue": issue_excerpt(t.get("problem_statement"), t["instance_id"], 520),
            "patch_files": pf[:6], "patch_files_total": len(pf),
            "test_file": tf[0] if tf else "", "test_files_total": len(tf),
            "f2p": len(t.get("FAIL_TO_PASS") or []),
            "probe": pinfo,
        })

    payload = {
        "kpi": {
            "total": len(tasks), "quality": len(quality),
            "probed": len(probe), "probe_hard": sum(1 for e in probe if e["hard"]),
            "sources": len(full_src), "languages": len(full_lang),
            "uniform_probed": len(uni), "uniform_hard": uni_hard,
        },
        "full": {
            "language": top_with_other(full_lang), "quality_language": top_with_other(qual_lang),
            "source": {"labels": [k for k, _ in qual_src.most_common()],
                       "counts": [v for _, v in qual_src.most_common()],
                       "total_counts": [full_src[k] for k, _ in qual_src.most_common()]},
            "task_type": {"labels": [k for k, _ in qual_type.most_common()],
                          "counts": [v for _, v in qual_type.most_common()],
                          "total_counts": [full_type[k] for k, _ in qual_type.most_common()]},
            "bracket": {"labels": BRACKETS, "counts": [full_br[b] for b in BRACKETS],
                        "quality_counts": [qual_br[b] for b in BRACKETS]},
            "gd_hist": gd_hist, "entropy_bins": ent_bins,
            "composite_hist": dict(sorted(comp_hist.items(), key=lambda kv: int(kv[0]))),
            "coupling_sample": coupling_sample,
        },
        "probe": {
            "models": models, "attempts": attempts, "errors": errors,
            "uniform": {
                "model": UNIFORM_MODEL, "n": len(uni), "hard": uni_hard,
                "hard_rate": round(uni_hard / len(uni), 3),
                "solved_dist": dict(sorted(solved_dist.items(), key=lambda kv: int(kv[0]))),
                "all_or_none_rate": round(all_or_none / len(uni), 3),
                "locate_not_fix": {"attempts": loc_att, "with_hit": loc_hit,
                                   "hit_unsolved": loc_hit_unsolved,
                                   "hit_rate": round(loc_hit / loc_att, 3) if loc_att else 0,
                                   "unsolved_given_hit": round(loc_hit_unsolved / loc_hit, 3) if loc_hit else 0},
                "by_composite": by_composite, "by_gd": by_gd,
                "by_bracket": by_bracket, "by_task_type": by_type,
            },
        },
        "curated": {
            "tasks": curated,
            "by_source": dict(cur_src.most_common()), "by_language": dict(cur_lang.most_common()),
            "by_task_type": dict(cur_type.most_common()),
            "by_bracket": {"labels": BRACKETS, "counts": [cur_br[b] for b in BRACKETS]},
            "composite_hist": dict(sorted(cur_comp.items(), key=lambda kv: int(kv[0]))),
            "gd_hist": dict(sorted(cur_gd.items(), key=lambda kv: int(kv[0]))),
        },
        "sources_table": sources_table,
        "lang_families": {"inner": lang_inner, "outer_labels": lang_outer_labels,
                          "outer_counts": lang_outer_counts, "outer_fam": lang_outer_fam},
        "bubble": {"pool": bubble, "curated": bubble_cur},
        "type_quartiles": type_quart,
        "dose_response": dose,
        "radar": radar,
        "stacked": stacked,
        "cases": cases,
        "funnel": [
            {"stage": "Ingested from 35 sources", "n": len(tasks)},
            {"stage": "Quality long tasks (composite ≥ 4)", "n": len(quality)},
            {"stage": "Uniform-model probed", "n": len(uni)},
            {"stage": "Pass all 3 gates", "n": 816},
            {"stage": "Curated 100", "n": 100},
        ],
    }
    OUT.write_text(json.dumps(payload))
    print(f"wrote {OUT} ({OUT.stat().st_size/1024:.0f} KB)")
    print("uniform by_composite:", by_composite)
    print("uniform by_bracket:", by_bracket)
    print("locate_not_fix:", payload["probe"]["uniform"]["locate_not_fix"])


if __name__ == "__main__":
    main()
