from graphlib import CycleError, TopologicalSorter

from .guardrails import record
from .models import PLANNER_MODEL, Plan
from .runtime import Gateway

SYSTEM = """You decompose a user's request into a small DAG of subtasks for independent workers.

- Use 2-8 subtasks. Fewer is better; don't split work that is naturally one step.
- Each subtask must be self-contained: a worker sees only its description and its dependencies' outputs.
- Only add a dependency when a step truly needs another step's output; independent steps run in parallel.
- Do not add a final "combine everything" step; synthesis happens automatically afterward."""


async def make_plan(gw: Gateway, prompt: str) -> Plan:
    plan = await gw.parse(
        Plan, purpose="planner", model=PLANNER_MODEL, effort="high", system=SYSTEM, user=prompt
    )
    try:
        validate(plan, gw.config.max_subtasks)
    except ValueError as e:
        record(gw.tracer, "plan-structure", "plan", False, str(e))
    record(gw.tracer, "plan-structure", "plan", True)
    return plan


def validate(plan: Plan, max_subtasks: int | None = None) -> list[str]:
    """Check size, unique ids, known dependencies, and no cycles. Returns a topological order."""
    if not plan.subtasks:
        raise ValueError("Plan has no subtasks")
    if max_subtasks and len(plan.subtasks) > max_subtasks:
        raise ValueError(f"Plan has {len(plan.subtasks)} subtasks; the limit is {max_subtasks}")
    ids = [t.id for t in plan.subtasks]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate subtask ids: {ids}")
    for task in plan.subtasks:
        missing = set(task.depends_on) - set(ids)
        if missing:
            raise ValueError(f"{task.id} depends on unknown subtasks: {sorted(missing)}")
    try:
        return list(TopologicalSorter({t.id: t.depends_on for t in plan.subtasks}).static_order())
    except CycleError as e:
        raise ValueError(f"Plan has a dependency cycle: {e.args[1]}") from e
