"""Compare two rawblock-bench results and gate on regressions."""

from __future__ import annotations

import json
from typing import Any

# metric name -> the direction that counts as "better"
METRICS: dict[str, str] = {
    "write_p50_ns": "lower",
    "write_p99_ns": "lower",
    "read_p50_ns": "lower",
    "read_p99_ns": "lower",
    "write_mib_s": "higher",
    "read_mib_s": "higher",
}
_CONFIG_KEYS = (
    "backend",
    "engine",
    "pattern",
    "block_bytes",
    "alignment",
    "objects",
    "rounds",
    "batch_size",
    "queue_depth",
    "odirect",
    "measurement_unit",
)


def load_result(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def compare_results(
    baseline: dict[str, Any],
    candidate: dict[str, Any],
    *,
    tolerance: float = 5.0,
) -> dict[str, Any]:
    """Compare measured metrics of two results.

    A regression is a change worse than ``tolerance`` percent in the bad
    direction: higher latency, or lower throughput. Environment and config
    differences do not fail the gate but are reported as warnings.
    """
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    warnings: list[str] = []
    if "schema_version" not in baseline or "schema_version" not in candidate:
        warnings.append("schema_version is missing from one or both results")
    elif baseline["schema_version"] != candidate["schema_version"]:
        warnings.append(
            f"schema_version differs: {baseline['schema_version']} -> {candidate['schema_version']}"
        )
    for key in _CONFIG_KEYS:
        b, c = baseline.get(key), candidate.get(key)
        if b != c:
            warnings.append(f"config differs: {key}: {b!r} -> {c!r}")
    raw_base_env = baseline.get("environment")
    raw_cand_env = candidate.get("environment")
    base_env = raw_base_env if isinstance(raw_base_env, dict) else {}
    cand_env = raw_cand_env if isinstance(raw_cand_env, dict) else {}
    for key in sorted(set(base_env) | set(cand_env)):
        b, c = base_env.get(key), cand_env.get(key)
        if b != c:
            warnings.append(f"environment differs: {key}: {b!r} -> {c!r}")

    metrics: dict[str, dict[str, Any]] = {}
    regressions: list[str] = []
    improvements: list[str] = []
    for name, direction in METRICS.items():
        if name not in baseline and name not in candidate:
            continue
        if name not in baseline or name not in candidate:
            missing = "baseline" if name not in baseline else "candidate"
            warnings.append(f"metric {name} missing from {missing}; skipped")
            continue
        b, c = baseline[name], candidate[name]
        if not _is_number(b) or not _is_number(c):
            warnings.append(f"metric {name} is not numeric; skipped")
            continue
        if b == 0:
            delta = None
            status = "n/a"
        else:
            delta = (c - b) / b * 100.0
            if direction == "higher":
                regressed = delta < -tolerance
                improved = delta > tolerance
            else:
                regressed = delta > tolerance
                improved = delta < -tolerance
            if regressed:
                status = "regression"
                regressions.append(name)
            elif improved:
                status = "improvement"
                improvements.append(name)
            else:
                status = "ok"
        metrics[name] = {
            "baseline": b,
            "candidate": c,
            "delta_pct": round(delta, 2) if delta is not None else None,
            "direction": direction,
            "status": status,
        }
    return {
        "tolerance_pct": tolerance,
        "ok": not regressions,
        "regressions": regressions,
        "improvements": improvements,
        "metrics": metrics,
        "warnings": warnings,
    }
