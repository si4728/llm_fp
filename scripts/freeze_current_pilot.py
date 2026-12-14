#!/usr/bin/env python3
"""Freeze the completed 18-case Gemini/Qwen3 pilot into reproducible metadata."""

from __future__ import annotations

import csv
import hashlib
import json
import platform
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "results" / "pilot" / "pilot-18cases-2026-11-08"
CASE_FILE = ROOT / "cases" / "delegation_improved_cases.json"

EXPERIMENTS = [
    ("gemini", "A", "config/gemini_group_a_llm_only.json", "results/raw/group-a-llm-only-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl", 90),
    ("gemini", "B", "config/gemini_group_b_tool_hybrid.json", "results/raw/group-b-tool-hybrid-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl", 90),
    ("gemini", "C", "config/gemini_group_c_multi_llm.json", "results/raw/group-c-multi-llm-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl", 180),
    ("gemini", "D", "config/gemini_group_d_adaptive.json", "results/raw/group-d-adaptive-gemini-3-5-flash-lite-001-full-rpm10-v1.jsonl", 180),
    ("qwen3-8b", "A", "config/qwen3_8b_group_a_llm_only.json", "results/raw/group-a-llm-only-qwen3-8b-q4-k-m-001-full-v1.jsonl", 90),
    ("qwen3-8b", "B", "config/qwen3_8b_group_b_tool_hybrid.json", "results/raw/group-b-tool-hybrid-qwen3-8b-q4-k-m-001-full-v1.jsonl", 90),
    ("qwen3-8b", "C", "config/qwen3_8b_group_c_multi_llm.json", "results/raw/group-c-multi-llm-qwen3-8b-q4-k-m-001-full-v1.jsonl", 180),
    ("qwen3-8b", "D", "config/qwen3_8b_group_d_adaptive.json", "results/raw/group-d-adaptive-qwen3-8b-q4-k-m-001-full-v1.jsonl", 180),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_latest(path: Path) -> tuple[list[dict], int]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    latest = {}
    for row in rows:
        key = (row.get("run_id"), row.get("model_id"), row.get("case_id"), row.get("repeat_id"))
        latest[key] = row
    return list(latest.values()), len(rows)


def profile_summary(family: str, group: str, model_id: str, rows: list[dict]) -> dict:
    correct = sum(row.get("oracle_correct") is True for row in rows)
    errors = Counter(row.get("error_type") for row in rows if row.get("error_type"))
    latencies = [float(row["total_latency_ms"]) for row in rows if row.get("total_latency_ms") is not None]
    case_counts = Counter(row.get("case_id") for row in rows)
    valid_by_case = defaultdict(list)
    for row in rows:
        if not row.get("error_type") and isinstance(row.get("executor_parsed"), dict):
            signature = json.dumps(row["executor_parsed"].get("result"), ensure_ascii=False, sort_keys=True)
        else:
            signature = "ERROR:" + str(row.get("error_type") or "UNKNOWN")
        valid_by_case[row.get("case_id")].append(signature)
    consistencies = [max(Counter(values).values()) / len(values) for values in valid_by_case.values()]
    return {
        "model_family": family,
        "group": group,
        "model_id": model_id,
        "runs": len(rows),
        "correct": correct,
        "oracle_accuracy": correct / len(rows),
        "error_count": sum(errors.values()),
        "error_types": json.dumps(dict(errors), ensure_ascii=False, sort_keys=True),
        "case_count": len(case_counts),
        "repeats_per_case_min": min(case_counts.values()),
        "repeats_per_case_max": max(case_counts.values()),
        "consistency_mean": statistics.mean(consistencies),
        "latency_mean_ms": statistics.mean(latencies) if latencies else None,
        "latency_p95_ms": sorted(latencies)[int((len(latencies) - 1) * 0.95 + 0.999999)] if latencies else None,
    }


def main() -> None:
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    if len(cases) != 18:
        raise SystemExit(f"Expected 18 frozen pilot cases, found {len(cases)}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    condition_rows = []
    case_rows = []
    experiment_entries = []
    total_unique = 0

    for family, group, config_rel, result_rel, expected in EXPERIMENTS:
        config_path = ROOT / config_rel
        result_path = ROOT / result_rel
        if not config_path.exists() or not result_path.exists():
            raise SystemExit(f"Missing pilot input: {config_rel if not config_path.exists() else result_rel}")
        rows, raw_count = load_latest(result_path)
        if len(rows) != expected:
            raise SystemExit(f"{result_rel}: expected {expected} unique runs, found {len(rows)}")
        total_unique += len(rows)

        by_profile = defaultdict(list)
        for row in rows:
            by_profile[row["model_id"]].append(row)
        for model_id, profile_rows in sorted(by_profile.items()):
            condition_rows.append(profile_summary(family, group, model_id, profile_rows))
            by_case = defaultdict(list)
            for row in profile_rows:
                by_case[row["case_id"]].append(row)
            for case_id, items in sorted(by_case.items()):
                correct = sum(item.get("oracle_correct") is True for item in items)
                case_rows.append({
                    "model_family": family,
                    "group": group,
                    "model_id": model_id,
                    "case_id": case_id,
                    "runs": len(items),
                    "correct": correct,
                    "oracle_accuracy": correct / len(items),
                    "errors": sum(bool(item.get("error_type")) for item in items),
                })

        experiment_entries.append({
            "model_family": family,
            "group": group,
            "config": config_rel,
            "config_sha256": sha256(config_path),
            "result": result_rel,
            "result_sha256": sha256(result_path),
            "raw_records": raw_count,
            "unique_runs": len(rows),
            "expected_unique_runs": expected,
        })

    if total_unique != 1080:
        raise SystemExit(f"Expected 1080 total unique pilot runs, found {total_unique}")

    model_artifacts = []
    seen_paths = set()
    for _, _, config_rel, _, _ in EXPERIMENTS:
        config = json.loads((ROOT / config_rel).read_text(encoding="utf-8"))
        pending = list(config.get("models", []))
        while pending:
            item = pending.pop()
            for key in ("router_model", "executor_model", "validator_model"):
                if isinstance(item.get(key), dict):
                    pending.append(item[key])
            model_path = item.get("model_path")
            if model_path and model_path not in seen_paths:
                seen_paths.add(model_path)
                path = Path(model_path)
                model_artifacts.append({
                    "path": model_path,
                    "size_bytes": path.stat().st_size if path.exists() else None,
                    "sha256": sha256(path) if path.exists() else None,
                })

    manifest = {
        "manifest_version": 1,
        "pilot_id": "pilot-18cases-2026-11-08",
        "status": "frozen",
        "scope": "Current A-D architecture; Experiment_1_Implementation_Request.md excluded.",
        "frozen_at": datetime.now(timezone.utc).isoformat(),
        "case_file": str(CASE_FILE.relative_to(ROOT)),
        "case_file_sha256": sha256(CASE_FILE),
        "unique_case_count": len(cases),
        "case_ids": [case["case_id"] for case in cases],
        "repeats_per_case": 5,
        "total_unique_runs": total_unique,
        "experiments": experiment_entries,
        "model_artifacts": model_artifacts,
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "derived_outputs": ["condition_summary.csv", "case_summary.csv"],
    }
    (OUTPUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for filename, rows in (("condition_summary.csv", condition_rows), ("case_summary.csv", case_rows)):
        with (OUTPUT_DIR / filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    print(json.dumps({
        "status": "frozen",
        "output_dir": str(OUTPUT_DIR),
        "total_unique_runs": total_unique,
        "conditions": len(condition_rows),
        "case_rows": len(case_rows),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
