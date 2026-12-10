"""Usage: python -m taskdag "your prompt" [--plan-only] [--budget USD] [--max-output-tokens N] [--no-judge]

Exit codes: 0 ok, 1 subtask or model-call failure, 2 guardrail failed, 3 budget cap hit.
"""

import argparse
import asyncio
import os
import sys
from dataclasses import asdict
from pathlib import Path

import anthropic

from . import metrics
from .executor import run_dag, synthesize, worst_case
from .guardrails import check_no_secrets
from .models import MODELS
from .planner import make_plan
from .router import JevRouter
from .runtime import Abort, Budget, BudgetExceeded, CallFailed, Config, Gateway, Tracer


def shout(title: str, body: str, tracer: Tracer) -> None:
    """Failures are loud: a banner on stderr that can't be mistaken for normal output."""
    red, reset = ("\033[1;97;41m", "\033[0m") if sys.stderr.isatty() else ("", "")
    bar = "█" * 64
    print(f"\n{red}{bar}\n  {title}\n{bar}{reset}\n{body}\n\nRun stopped. Trace: {tracer.path}\n", file=sys.stderr)


def print_plan(plan, routes) -> None:
    print(f"\nGoal: {plan.goal}\n")
    for task in plan.subtasks:
        route = routes[task.id]
        conf = f", confidence={route.confidence:.2f}" if route.confidence is not None else ""
        deps = f"  <- {', '.join(task.depends_on)}" if task.depends_on else ""
        print(f"[{task.id}] {MODELS[route.model_key].id} / effort={route.effort} ({route.source}{conf}){deps}")
        print(f"    {task.description}")
    print()


def parse_args() -> tuple[argparse.Namespace, Config]:
    defaults = Config()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("prompt", nargs="?", help="Prompt to run (reads stdin if omitted)")
    parser.add_argument("--plan-only", action="store_true", help="Plan, route, and estimate cost; don't execute")
    parser.add_argument(
        "--budget",
        type=float,
        default=float(os.environ.get("TASKDAG_BUDGET_USD", defaults.budget_usd)),
        help=f"Hard USD cap per run (default {defaults.budget_usd}, or $TASKDAG_BUDGET_USD)",
    )
    parser.add_argument("--max-output-tokens", type=int, default=defaults.max_output_tokens)
    parser.add_argument("--concurrency", type=int, default=defaults.concurrency)
    parser.add_argument("--no-judge", action="store_true", help="Skip the LLM output-judge guardrail")
    parser.add_argument("--trace-dir", type=Path, default=defaults.trace_dir)
    args = parser.parse_args()
    if not args.prompt:
        args.prompt = sys.stdin.read().strip()
    if not args.prompt:
        parser.error("no prompt given")
    config = Config(
        budget_usd=args.budget,
        max_output_tokens=args.max_output_tokens,
        concurrency=args.concurrency,
        judge_outputs=not args.no_judge,
        trace_dir=args.trace_dir,
    )
    return args, config


async def run(args: argparse.Namespace, config: Config, gw: Gateway) -> int:
    tracer, budget = gw.tracer, gw.budget
    check_no_secrets(tracer, args.prompt, "input prompt")  # before the prompt is traced or sent anywhere
    tracer.event("prompt", prompt=args.prompt)

    router = JevRouter()
    if router.unavailable_reason:
        print(f"! Jev unavailable ({router.unavailable_reason}); every subtask uses the default route.")

    print("Planning...")
    plan = await make_plan(gw, args.prompt)
    tracer.event("plan", plan=plan.model_dump())
    print("Routing with Jev...")
    routes = await router.route_all(plan)
    for task_id, route in routes.items():
        tracer.event("route", task_id=task_id, model=MODELS[route.model_key].id, **asdict(route))
    print_plan(plan, routes)

    costs = worst_case(plan, routes, args.prompt, config)
    budget.worst_case = budget.spent + sum(costs.values())
    tracer.event("preflight", spent_usd=budget.spent, worst_case_usd=budget.worst_case, breakdown=costs)
    print(f"Worst-case cost: ${budget.worst_case:.4f} (spent so far ${budget.spent:.4f}, cap ${budget.limit:.2f})")
    if budget.worst_case > budget.limit:
        top = sorted(costs.items(), key=lambda kv: -kv[1])[:5]
        lines = "\n".join(f"  {name:<32} ${cost:.4f}" for name, cost in top)
        raise BudgetExceeded(
            f"Worst-case cost ${budget.worst_case:.4f} exceeds the ${budget.limit:.2f} cap. Nothing was executed.\n"
            f"Largest items:\n{lines}\n"
            "Raise --budget, lower --max-output-tokens, or pass --no-judge."
        )
    if args.plan_only:
        return 0

    print("\nExecuting DAG...")
    results = await run_dag(gw, plan, routes)
    print("\nSynthesizing...\n")
    answer = await synthesize(gw, args.prompt, results)
    check_no_secrets(tracer, answer, "final answer")
    tracer.event("answer", answer=answer)
    print(answer)
    return 0 if all(r.status == "ok" for r in results.values()) else 1


def load_env_file() -> None:
    """Load API keys from the nearest .env if python-dotenv is installed. Real env vars take precedence."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


async def main() -> int:
    load_env_file()
    args, config = parse_args()
    tracer = Tracer(config.trace_dir)
    budget = Budget(config.budget_usd)
    gw = Gateway(anthropic.AsyncAnthropic(), config, budget, tracer)
    tracer.event("run_start", config=asdict(config))
    exit_code = 1
    try:
        exit_code = await run(args, config, gw)
    except Abort as e:
        exit_code = e.exit_code
        tracer.event("abort", kind=type(e).__name__, message=str(e))
        shout(e.title, str(e), tracer)
    except (anthropic.APIError, CallFailed) as e:
        tracer.event("error", kind=type(e).__name__, message=str(e))
        shout("MODEL CALL FAILED", str(e), tracer)
    finally:
        m = metrics.compute(tracer, budget)
        tracer.event("run_end", exit_code=exit_code, metrics=m)
        metrics.print_summary(tracer, m)
    return exit_code


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
