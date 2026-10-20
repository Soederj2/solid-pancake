import asyncio
from dataclasses import dataclass

import anthropic

from .models import MODELS, SYNTHESIS_MODEL, Plan, Subtask
from .planner import validate
from .router import Route

WORKER_SYSTEM = (
    "You are one worker in a larger pipeline. Complete only the subtask you are given, "
    "using the upstream results provided. Return just the result, without preamble."
)


@dataclass
class Result:
    task_id: str
    status: str  # "ok" | "failed" | "skipped"
    output: str
    model: str | None = None


async def call_claude(client: anthropic.AsyncAnthropic, model: str, effort: str, system: str, user: str) -> str:
    kwargs = dict(
        model=model,
        max_tokens=64000,
        output_config={"effort": effort},
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if model == MODELS["haiku"].id:
        stream = client.messages.stream(**kwargs)  # Haiku has no server-side refusal fallback.
    else:
        stream = client.beta.messages.stream(
            **kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default"
        )
    async with stream as s:
        message = await s.get_final_message()
    if message.stop_reason == "refusal":
        raise RuntimeError("model refused")
    if message.stop_reason == "max_tokens":
        raise RuntimeError("output truncated at max_tokens")
    return "".join(b.text for b in message.content if b.type == "text")


def build_worker_prompt(goal: str, task: Subtask, upstream: dict[str, str]) -> str:
    parts = [f"Overall goal: {goal}", f"Your subtask: {task.description}"]
    for dep_id, output in upstream.items():
        parts.append(f'<upstream id="{dep_id}">\n{output}\n</upstream>')
    return "\n\n".join(parts)


async def run_dag(
    client: anthropic.AsyncAnthropic, plan: Plan, routes: dict[str, Route], concurrency: int = 4
) -> dict[str, Result]:
    order = validate(plan)
    by_id = {t.id: t for t in plan.subtasks}
    limit = asyncio.Semaphore(concurrency)
    jobs: dict[str, asyncio.Task[Result]] = {}

    async def run(task: Subtask) -> Result:
        deps = [await jobs[d] for d in task.depends_on]
        if any(d.status != "ok" for d in deps):
            print(f"  - {task.id}: skipped (upstream failed)")
            return Result(task.id, "skipped", "")
        route = routes[task.id]
        model = MODELS[route.model_key].id
        prompt = build_worker_prompt(plan.goal, task, {d.task_id: d.output for d in deps})
        async with limit:
            print(f"  > {task.id}: running on {model} (effort={route.effort})")
            try:
                output = await call_claude(client, model, route.effort, WORKER_SYSTEM, prompt)
            except (anthropic.APIError, RuntimeError) as e:
                print(f"  x {task.id}: failed ({e})")
                return Result(task.id, "failed", str(e), model)
        print(f"  ✓ {task.id}: done")
        return Result(task.id, "ok", output, model)

    # Create in topological order so every dependency's job exists before anything awaits it.
    for task_id in order:
        jobs[task_id] = asyncio.create_task(run(by_id[task_id]))
    return {task_id: await job for task_id, job in jobs.items()}


async def synthesize(client: anthropic.AsyncAnthropic, prompt: str, plan: Plan, results: dict[str, Result]) -> str:
    sections = "\n\n".join(
        f'<result id="{r.task_id}" status="{r.status}">\n{r.output}\n</result>' for r in results.values()
    )
    return await call_claude(
        client,
        SYNTHESIS_MODEL,
        "medium",
        "Combine the subtask results into one complete answer to the user's original request. "
        "If any subtask failed or was skipped, say what is missing.",
        f"Original request:\n{prompt}\n\nSubtask results:\n{sections}",
    )
