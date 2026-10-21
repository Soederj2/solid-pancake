"""Run metrics computed from trace events."""

import math
import time
from collections import Counter, defaultdict

from .runtime import Budget, Tracer


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


def compute(tracer: Tracer, budget: Budget) -> dict:
    calls = tracer.of_type("llm_call")
    tasks = tracer.of_type("task_end")
    routes = tracer.of_type("route")
    guards = tracer.of_type("guardrail")
    latencies = [c["latency_s"] for c in calls]
    cost_by_purpose: dict[str, float] = defaultdict(float)
    for c in calls:
        cost_by_purpose[c["purpose"]] += c["cost_usd"]
    statuses = Counter(t["status"] for t in tasks)
    confidences = [r["confidence"] for r in routes if r.get("confidence") is not None]
    jev_latencies = [r["latency_s"] for r in routes if r.get("latency_s") is not None]

    return {
        "wall_time_s": round(time.monotonic() - tracer.started, 2),
        "cost_usd": round(budget.spent, 6),
        "budget_usd": budget.limit,
        "budget_used_pct": round(100 * budget.spent / budget.limit, 1) if budget.limit else None,
        "worst_case_usd": round(budget.worst_case, 6) if budget.worst_case is not None else None,
        "llm_calls": len(calls),
        "calls_by_purpose": dict(Counter(c["purpose"] for c in calls)),
        "cost_by_purpose": {k: round(v, 6) for k, v in cost_by_purpose.items()},
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "latency_p50_s": percentile(latencies, 50),
        "latency_p95_s": percentile(latencies, 95),
        "routing": dict(Counter(r["model"] for r in routes)),
        "route_sources": dict(Counter(r["source"] for r in routes)),
        "mean_route_confidence": round(sum(confidences) / len(confidences), 3) if confidences else None,
        "jev_calls": len(jev_latencies),
        "jev_latency_s": round(sum(jev_latencies), 3),
        "tasks": dict(statuses),
        "task_failure_rate": round((statuses["failed"] + statuses["skipped"]) / len(tasks), 3) if tasks else None,
        "guardrails_passed": sum(g["passed"] for g in guards),
        "guardrails_failed": sum(not g["passed"] for g in guards),
    }


def print_summary(tracer: Tracer, m: dict) -> None:
    calls = tracer.of_type("llm_call")
    task_cost: dict[str, float] = defaultdict(float)
    for c in calls:
        if c["task_id"]:
            task_cost[c["task_id"]] += c["cost_usd"]

    print(f"\n── Metrics · run {tracer.run_id} " + "─" * 20)
    for t in tracer.of_type("task_end"):
        model = f"{t['model'] or '-'}/{t['effort']}"
        print(f"  {t['task_id']:<24} {t['status']:<8} {model:<26} ${task_cost[t['task_id']]:.4f}  {t['latency_s']:.1f}s")
    worst = f", worst case ${m['worst_case_usd']:.4f}" if m["worst_case_usd"] is not None else ""
    print(f"  cost        ${m['cost_usd']:.4f} of ${m['budget_usd']:.2f} cap ({m['budget_used_pct']}%){worst}")
    by_purpose = ", ".join(f"{k} {v}" for k, v in m["calls_by_purpose"].items())
    print(f"  calls       {m['llm_calls']} ({by_purpose})  tokens in {m['input_tokens']:,} / out {m['output_tokens']:,}")
    p50 = f"{m['latency_p50_s']:.1f}s" if m["latency_p50_s"] is not None else "-"
    p95 = f"{m['latency_p95_s']:.1f}s" if m["latency_p95_s"] is not None else "-"
    print(f"  latency     p50 {p50}  p95 {p95}  wall {m['wall_time_s']:.1f}s")
    if m["routing"]:
        routing = ", ".join(f"{k} ×{v}" for k, v in m["routing"].items())
        conf = f", mean confidence {m['mean_route_confidence']}" if m["mean_route_confidence"] is not None else ""
        print(f"  routing     {routing}  ({m['route_sources']}{conf}; jev {m['jev_latency_s']}s)")
    if m["tasks"]:
        print(f"  tasks       {m['tasks']}  failure rate {m['task_failure_rate']:.0%}")
    print(f"  guardrails  {m['guardrails_passed']} passed, {m['guardrails_failed']} failed")
    print(f"  trace       {tracer.path}")
