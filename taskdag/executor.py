import asyncio
import time
from dataclasses import dataclass

import anthropic

from .guardrails import JUDGE_SYSTEM, check_no_secrets, check_output, judge_input_bound
from .models import JUDGE_MODEL, MODELS, PRICING, SYNTHESIS_MODEL, Plan, Subtask
from .planner import validate
from .router import Route
from .runtime import Abort, CallFailed, Config, Gateway, estimate_tokens

WORKER_SYSTEM = (
    "You are one worker in a larger pipeline. Complete only the subtask you are given, "
    "using the upstream results provided. Return just the result, without preamble."
)
SYNTH_SYSTEM = (
    "Combine the subtask results into one complete answer to the user's original request. "
    "If any subtask failed or was skipped, say what is missing."
)
UPSTREAM_OVERHEAD_TOKENS = 200  # tags, ids, and short error strings around each upstream result


@dataclass
class Result:
    task_id: str
    status: str  # "ok" | "failed" | "skipped"
    output: str
    model: str | None = None
    output_tokens: int = 0


def build_worker_prompt(goal: str, task: Subtask, upstream: dict[str, str]) -> str:
    parts = [f"Overall goal: {goal}", f"Your subtask: {task.description}"]
    for dep_id, output in upstream.items():
        parts.append(f'<upstream id="{dep_id}">\n{output}\n</upstream>')
    return "\n\n".join(parts)


def worker_input_bound(goal: str, task: Subtask, upstream_tokens: list[int]) -> int:
    base = estimate_tokens(WORKER_SYSTEM + build_worker_prompt(goal, task, {}))
    return base + sum(t + UPSTREAM_OVERHEAD_TOKENS for t in upstream_tokens)


def synthesis_input_bound(prompt: str, result_tokens: list[int]) -> int:
    return estimate_tokens(SYNTH_SYSTEM + prompt) + sum(t + UPSTREAM_OVERHEAD_TOKENS for t in result_tokens)


def worst_case(plan: Plan, routes: dict[str, Route], prompt: str, config: Config) -> dict[str, float]:
    """Upper bound on what executing this plan can cost, using the same bounds the gateway reserves."""
    cap = config.max_output_tokens
    costs: dict[str, float] = {}
    for task in plan.subtasks:
        model = MODELS[routes[task.id].model_key].id
        inp = worker_input_bound(plan.goal, task, [cap] * len(task.depends_on))
        costs[f"subtask:{task.id}"] = PRICING[model].cost(inp, cap)
        if config.judge_outputs:
            costs[f"judge:{task.id}"] = PRICING[JUDGE_MODEL].cost(
                judge_input_bound(plan.goal, task, cap), config.judge_max_tokens
            )
    inp = synthesis_input_bound(prompt, [cap] * len(plan.subtasks))
    costs["synthesis"] = PRICING[SYNTHESIS_MODEL].cost(inp, cap)
    return costs


async def run_dag(gw: Gateway, plan: Plan, routes: dict[str, Route]) -> dict[str, Result]:
    order = validate(plan)
    by_id = {t.id: t for t in plan.subtasks}
    limit = asyncio.Semaphore(gw.config.concurrency)
    jobs: dict[str, asyncio.Task[Result]] = {}

    def finish(result: Result, task: Subtask, started: float, error: str | None = None) -> Result:
        gw.tracer.event(
            "task_end",
            task_id=task.id,
            status=result.status,
            model=result.model,
            effort=routes[task.id].effort,
            latency_s=round(time.monotonic() - started, 3),
            output=result.output if result.status == "ok" else None,
            error=error,
        )
        return result

    async def run(task: Subtask) -> Result:
        deps = [await jobs[d] for d in task.depends_on]
        started = time.monotonic()
        if any(d.status != "ok" for d in deps):
            print(f"  - {task.id}: skipped (upstream failed)")
            return finish(Result(task.id, "skipped", ""), task, started)
        route = routes[task.id]
        model = MODELS[route.model_key].id
        async with limit:
            print(f"  > {task.id}: running on {model} (effort={route.effort})")
            try:
                output, output_tokens = await gw.text(
                    purpose="subtask",
                    task_id=task.id,
                    model=model,
                    effort=route.effort,
                    system=WORKER_SYSTEM,
                    user=build_worker_prompt(plan.goal, task, {d.task_id: d.output for d in deps}),
                    input_bound_tokens=worker_input_bound(plan.goal, task, [d.output_tokens for d in deps]),
                )
            except (anthropic.APIError, CallFailed) as e:
                print(f"  x {task.id}: failed ({e})")
                return finish(Result(task.id, "failed", str(e), model), task, started, str(e))
            check_no_secrets(gw.tracer, output, f"subtask {task.id} output")
            if gw.config.judge_outputs:
                await check_output(gw, plan.goal, task, output, output_tokens)
        print(f"  ✓ {task.id}: done")
        return finish(Result(task.id, "ok", output, model, output_tokens), task, started)

    try:
        # TaskGroup cancels every other subtask the moment one raises an Abort.
        async with asyncio.TaskGroup() as group:
            for task_id in order:  # topological order: dependencies' jobs exist before anything awaits them
                jobs[task_id] = group.create_task(run(by_id[task_id]))
    except ExceptionGroup as group_error:
        raise first_abort(group_error) or group_error
    return {task_id: job.result() for task_id, job in jobs.items()}


def first_abort(group: ExceptionGroup) -> Abort | None:
    for error in group.exceptions:
        if isinstance(error, ExceptionGroup):
            if found := first_abort(error):
                return found
        elif isinstance(error, Abort):
            return error
    return None


async def synthesize(gw: Gateway, prompt: str, results: dict[str, Result]) -> str:
    sections = "\n\n".join(
        f'<result id="{r.task_id}" status="{r.status}">\n{r.output}\n</result>' for r in results.values()
    )
    answer, _ = await gw.text(
        purpose="synthesis",
        model=SYNTHESIS_MODEL,
        effort="medium",
        system=SYNTH_SYSTEM,
        user=f"Original request:\n{prompt}\n\nSubtask results:\n{sections}",
        input_bound_tokens=synthesis_input_bound(prompt, [r.output_tokens for r in results.values()]),
    )
    return answer
