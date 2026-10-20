"""Usage: python -m taskdag "your prompt" [--plan-only] [--concurrency N]"""

import argparse
import asyncio
import sys

import anthropic
from dotenv import load_dotenv

from .executor import run_dag, synthesize
from .models import MODELS
from .planner import make_plan
from .router import JevRouter


def print_plan(plan, routes) -> None:
    print(f"\nGoal: {plan.goal}\n")
    for task in plan.subtasks:
        route = routes[task.id]
        conf = f", confidence={route.confidence:.2f}" if route.confidence is not None else ""
        deps = f"  <- {', '.join(task.depends_on)}" if task.depends_on else ""
        print(f"[{task.id}] {MODELS[route.model_key].id} / effort={route.effort} ({route.source}{conf}){deps}")
        print(f"    {task.description}")
    print()


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prompt", nargs="?", help="Prompt to run (reads stdin if omitted)")
    parser.add_argument("--plan-only", action="store_true", help="Plan and route, but don't execute")
    parser.add_argument("--concurrency", type=int, default=4, help="Max subtasks running at once")
    args = parser.parse_args()
    prompt = args.prompt or sys.stdin.read().strip()
    if not prompt:
        parser.error("no prompt given")

    load_dotenv()  # pick up keys from .env; real env vars take precedence
    client = anthropic.AsyncAnthropic()
    router = JevRouter()
    if router.unavailable_reason:
        print(f"! Jev unavailable ({router.unavailable_reason}); every subtask uses the default route.")

    print("Planning...")
    plan = await make_plan(client, prompt)
    print("Routing with Jev...")
    routes = await router.route_all(plan)
    print_plan(plan, routes)
    if args.plan_only:
        return 0

    print("Executing DAG...")
    results = await run_dag(client, plan, routes, args.concurrency)
    print("\nSynthesizing...\n")
    print(await synthesize(client, prompt, plan, results))
    return 0 if all(r.status == "ok" for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
