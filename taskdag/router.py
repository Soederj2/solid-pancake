import asyncio
import os
import time
from dataclasses import dataclass, replace

from .models import EFFORTS, MODELS, Plan, Subtask


@dataclass
class Route:
    model_key: str
    effort: str
    confidence: float | None = None
    probabilities: dict[str, float] | None = None
    source: str = "jev"  # "jev" | "default" (Jev unavailable) | "jev-error"
    latency_s: float | None = None


DEFAULT_ROUTE = Route("sonnet", "medium", source="default")


class JevRouter:
    """Asks Jev to pick a model and effort for each subtask. Falls back to DEFAULT_ROUTE if Jev is unavailable."""

    def __init__(self) -> None:
        self.unavailable_reason: str | None = None
        try:
            import typesafe_sdk
        except ImportError:
            self.unavailable_reason = "typesafe-sdk is not installed"
            return
        if not os.environ.get("TYPESAFE_API_KEY"):
            self.unavailable_reason = "TYPESAFE_API_KEY is not set"
            return
        self._sdk = typesafe_sdk

    async def route_all(self, plan: Plan) -> dict[str, Route]:
        if self.unavailable_reason:
            return {t.id: DEFAULT_ROUTE for t in plan.subtasks}
        # The SDK is synchronous; run all decisions on one client in a worker thread.
        return await asyncio.to_thread(self._route_all_sync, plan)

    def _route_all_sync(self, plan: Plan) -> dict[str, Route]:
        Choice = self._sdk.Choice
        questions = {
            "model": Choice(
                instructions="Which model should handle this subtask? Pick the cheapest one that will do it well.",
                criteria={key: spec.description for key, spec in MODELS.items()},
            ),
            "effort": Choice(
                instructions="How much reasoning effort does this subtask need?",
                criteria=EFFORTS,
            ),
        }
        with self._sdk.TypeSafeClient() as client:
            return {t.id: self._route_one(client, questions, plan, t) for t in plan.subtasks}

    def _route_one(self, client, questions, plan: Plan, task: Subtask) -> Route:
        state = {
            "overall_goal": plan.goal,
            "subtask": task.description,
            "num_dependencies": len(task.depends_on),
        }
        start = time.monotonic()
        try:
            answers = client.system_one(state=state, questions=questions).answers
        except Exception as e:  # Never let routing failure sink the run.
            print(f"  ! Jev routing failed for {task.id} ({e}); using default route")
            return replace(DEFAULT_ROUTE, source="jev-error")
        latency = round(time.monotonic() - start, 3)
        model, effort = answers["model"], answers["effort"]
        if model.choice not in MODELS or effort.choice not in EFFORTS:
            return replace(DEFAULT_ROUTE, source="jev-error", latency_s=latency)
        return Route(
            model_key=model.choice,
            effort=effort.choice,
            confidence=getattr(model, "confidence", None),
            probabilities=getattr(model, "probabilities", None),
            latency_s=latency,
        )
