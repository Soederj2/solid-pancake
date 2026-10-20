from graphlib import CycleError, TopologicalSorter

import anthropic

from .models import PLANNER_MODEL, Plan

SYSTEM = """You decompose a user's request into a small DAG of subtasks for independent workers.

- Use 2-8 subtasks. Fewer is better; don't split work that is naturally one step.
- Each subtask must be self-contained: a worker sees only its description and its dependencies' outputs.
- Only add a dependency when a step truly needs another step's output; independent steps run in parallel.
- Do not add a final "combine everything" step; synthesis happens automatically afterward."""


async def make_plan(client: anthropic.AsyncAnthropic, prompt: str) -> Plan:
    response = await client.messages.parse(
        model=PLANNER_MODEL,
        max_tokens=16000,
        output_config={"effort": "high"},
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_format=Plan,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Planner refused the request.")
    plan = response.parsed_output
    validate(plan)
    return plan


def validate(plan: Plan) -> list[str]:
    """Check ids are unique, dependencies exist, and there are no cycles. Returns a topological order."""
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
