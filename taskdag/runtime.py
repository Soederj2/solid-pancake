"""Run-wide plumbing: config, budget cap, tracing, and the gateway every model call goes through."""

import json
import math
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

import anthropic

from .models import MOST_EXPENSIVE_PRICE, NO_FALLBACK_MODELS, PRICING

SCHEMA_OVERHEAD_TOKENS = 1000  # structured-output schema injected into the prompt


@dataclass
class Config:
    # Deliberately conservative defaults. Raise them with CLI flags once you trust the costs.
    budget_usd: float = 0.50  # hard cap per run, checked against worst-case cost before anything runs
    max_output_tokens: int = 4000  # per call, includes thinking; bounds the worst case
    judge_max_tokens: int = 2000
    max_subtasks: int = 8
    concurrency: int = 4
    judge_outputs: bool = True
    trace_dir: Path = Path("runs")


class Abort(Exception):
    """A failure that stops the whole run. Never caught and continued past."""

    title = "RUN ABORTED"
    exit_code = 1


class BudgetExceeded(Abort):
    title = "BUDGET CAP HIT"
    exit_code = 3


class GuardrailFailed(Abort):
    title = "GUARDRAIL FAILED"
    exit_code = 2

    def __init__(self, check: str, subject: str, reason: str) -> None:
        self.check, self.subject, self.reason = check, subject, reason
        super().__init__(f"check:   {check}\nsubject: {subject}\nreason:  {reason}")


class CallFailed(RuntimeError):
    """A model call completed but its result is unusable (refusal, truncation)."""


def estimate_tokens(text: str) -> int:
    """Deliberately high estimate so worst-case budgets err on the safe side.

    ASCII is counted at ~2 chars/token. Every non-ASCII UTF-8 byte counts as a full token, which
    keeps CJK, emoji, and other multi-byte text from being underestimated (a single such character
    can be one or more tokens).
    """
    data = text.encode("utf-8")
    ascii_chars = sum(1 for b in data if b < 0x80)
    return math.ceil(ascii_chars / 2) + (len(data) - ascii_chars) + 50


class Budget:
    """Reserve each call's worst-case cost before sending, then settle to the actual cost."""

    def __init__(self, limit_usd: float) -> None:
        self.limit = limit_usd
        self.spent = 0.0
        self.reserved = 0.0
        self.worst_case: float | None = None  # set by the preflight check

    def reserve(self, amount: float, label: str) -> None:
        if self.spent + self.reserved + amount > self.limit:
            raise BudgetExceeded(
                f"{label} could cost up to ${amount:.4f}, with ${self.spent:.4f} spent and "
                f"${self.reserved:.4f} reserved against the ${self.limit:.2f} cap.\n"
                "Raise --budget or lower --max-output-tokens."
            )
        self.reserved += amount

    def settle(self, reserved: float, actual: float, label: str) -> None:
        self.reserved -= reserved
        self.spent += actual
        if self.spent > self.limit:
            raise BudgetExceeded(f"Spent ${self.spent:.4f} after {label}, over the ${self.limit:.2f} cap.")


class Tracer:
    """Appends one JSON object per event to runs/<run_id>.jsonl and keeps them in memory for metrics."""

    def __init__(self, trace_dir: Path) -> None:
        self.run_id = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
        trace_dir.mkdir(parents=True, exist_ok=True)
        self.path = trace_dir / f"{self.run_id}.jsonl"
        self.started = time.monotonic()
        self.events: list[dict] = []

    def event(self, type: str, **data) -> None:
        record = {"ts": round(time.time(), 3), "run_id": self.run_id, "type": type, **data}
        self.events.append(record)
        with self.path.open("a") as f:
            f.write(json.dumps(record, default=str) + "\n")

    def of_type(self, type: str) -> list[dict]:
        return [e for e in self.events if e["type"] == type]


class Gateway:
    """Single choke point for Claude calls: budget reservation, fallbacks, cost accounting, tracing.

    Call outputs are deliberately not traced here; callers trace them after guardrails pass.
    """

    def __init__(self, client: anthropic.AsyncAnthropic, config: Config, budget: Budget, tracer: Tracer) -> None:
        self.client, self.config, self.budget, self.tracer = client, config, budget, tracer

    async def text(self, **kwargs) -> tuple[str, int]:
        """Returns (text, output_tokens). output_tokens bounds the text's size for downstream budgeting."""
        message = await self._call(**kwargs)
        return "".join(b.text for b in message.content if b.type == "text"), message.usage.output_tokens

    async def parse(self, output_format, **kwargs):
        message = await self._call(output_format=output_format, **kwargs)
        if message.parsed_output is None:
            raise CallFailed(f"{kwargs['purpose']}: response did not match the expected schema")
        return message.parsed_output

    async def _call(
        self,
        *,
        purpose: str,
        model: str,
        effort: str,
        system: str,
        user: str,
        task_id: str | None = None,
        max_tokens: int | None = None,
        input_bound_tokens: int | None = None,
        output_format=None,
    ):
        max_tokens = max_tokens or self.config.max_output_tokens
        label = f"{purpose}:{task_id}" if task_id else purpose
        input_bound = input_bound_tokens or estimate_tokens(system + user)
        if output_format is not None:
            input_bound += SCHEMA_OVERHEAD_TOKENS
        worst = PRICING[model].cost(input_bound, max_tokens)
        self.budget.reserve(worst, label)

        request = dict(
            model=model,
            max_tokens=max_tokens,
            output_config={"effort": effort},
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        api = self.client.messages
        if model not in NO_FALLBACK_MODELS:
            api = self.client.beta.messages
            request |= dict(betas=["server-side-fallback-2026-07-01"], fallbacks="default")

        start = time.monotonic()
        try:
            if output_format is not None:
                message = await api.parse(**request, output_format=output_format)
            else:
                async with api.stream(**request) as stream:
                    message = await stream.get_final_message()
        except BaseException:
            self.budget.settle(worst, 0.0, label)  # release the reservation; failed requests aren't billed
            raise

        # A refusal fallback can serve the request on another model. Price it at that model's rate,
        # or at the most expensive known rate if we have no price for it.
        served_by = message.model or model
        usage = message.usage
        cost = PRICING.get(served_by, MOST_EXPENSIVE_PRICE).cost(
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_input_tokens or 0,
            usage.cache_creation_input_tokens or 0,
        )
        self.tracer.event(
            "llm_call",
            purpose=purpose,
            task_id=task_id,
            model=model,
            served_by=served_by,
            effort=effort,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cost_usd=round(cost, 6),
            worst_case_usd=round(worst, 6),
            latency_s=round(time.monotonic() - start, 3),
            stop_reason=message.stop_reason,
            request_id=getattr(message, "_request_id", None),
        )
        self.budget.settle(worst, cost, label)

        if message.stop_reason == "refusal":
            raise CallFailed(f"{label}: {served_by} refused")
        if message.stop_reason == "max_tokens":
            raise CallFailed(f"{label}: hit max_tokens={max_tokens}; raise --max-output-tokens")
        return message
