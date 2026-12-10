from dataclasses import dataclass

from pydantic import BaseModel, Field


class Subtask(BaseModel):
    id: str = Field(description="Short unique kebab-case slug, e.g. 'outline-api'.")
    description: str = Field(
        description="Self-contained instruction for this step. Assume the worker sees only this "
        "text plus the outputs of its dependencies."
    )
    depends_on: list[str] = Field(
        description="ids of subtasks whose output this step needs. Empty if independent."
    )


class Plan(BaseModel):
    goal: str = Field(description="One-sentence restatement of what the user wants.")
    subtasks: list[Subtask]


@dataclass(frozen=True)
class ModelSpec:
    id: str
    description: str  # shown to Jev as the choice criterion
    default: bool = False  # exactly one model is the default (used for planning and synthesis)


# Keys are what Jev chooses between; descriptions are its decision criteria.
# To change the default, move `default=True` to another model.
MODELS: dict[str, ModelSpec] = {
    "haiku": ModelSpec(
        "claude-haiku-5-5",
        "Fastest and cheapest. Simple lookups, formatting, classification, short rewrites, boilerplate.",
        default=False,
    ),
    "sonnet": ModelSpec(
        "claude-sonnet-5-5",
        "Strong everyday model. Most coding, writing, analysis, and moderate multi-step reasoning.",
        default=False,
    ),
    "opus": ModelSpec(
        "claude-opus-5-5",
        "Deep reasoning. Hard debugging, system design, nuanced analysis, long careful outputs.",
        default=True,
    ),
    # Disabled by default: ~2.5x Opus pricing. Uncomment to let Jev route the hardest subtasks here.
    # "fable": ModelSpec(
    #     "claude-fable-5-1",
    #     "Most capable and most expensive. Only for the hardest open-ended research or reasoning.",
    #     default=False,
    # ),
}

_defaults = [spec.id for spec in MODELS.values() if spec.default]
if len(_defaults) != 1:
    raise ValueError(f"Exactly one model in MODELS must have default=True, found {len(_defaults)}: {_defaults}")
DEFAULT_MODEL = _defaults[0]

EFFORTS: dict[str, str] = {
    "low": "Straightforward; little deliberation needed.",
    "medium": "Some reasoning or care required.",
    "high": "Hard; correctness depends on thorough reasoning.",
}

PLANNER_MODEL = DEFAULT_MODEL
SYNTHESIS_MODEL = DEFAULT_MODEL
JUDGE_MODEL = "claude-haiku-5-5"  # output guardrail; cheap on purpose

# Models with no server-side refusal fallback.
NO_FALLBACK_MODELS = {"claude-haiku-5-5"}


@dataclass(frozen=True)
class Price:
    """USD per million tokens. Cache writes are billed at 1.25x input (5-minute TTL)."""

    input: float
    output: float
    cache_read: float
    long_context: tuple[int, float, float] | None = None  # (threshold, input, output) above threshold

    def cost(self, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
        rate_in, rate_out = self.input, self.output
        if self.long_context and input_tokens + cache_read + cache_write > self.long_context[0]:
            _, rate_in, rate_out = self.long_context
        return (
            input_tokens * rate_in
            + cache_write * rate_in * 1.25
            + cache_read * self.cache_read
            + output_tokens * rate_out
        ) / 1_000_000


# Anthropic first-party list prices as of 2026-10. Covers every model this package can call,
# whether or not it is in MODELS, plus previous-generation models a refusal fallback may serve
# from. Cache-read rates marked "assumed" are 0.1x input.
PRICING: dict[str, Price] = {
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01, long_context=(100_000, 0.50, 2.50)),  # cache read assumed
    "claude-sonnet-5-5": Price(2.00, 10.00, 0.20),
    "claude-opus-5-5": Price(4.00, 20.00, 0.20),
    "claude-fable-5-1": Price(10.00, 50.00, 0.25),
    # Possible fallback targets
    "claude-sonnet-5": Price(2.00, 10.00, 0.20),  # cache read assumed
    "claude-opus-5": Price(5.00, 25.00, 0.50),  # cache read assumed
    "claude-opus-4-8": Price(5.00, 25.00, 0.50),  # cache read assumed
}
# Used for any serving model missing from PRICING, so an unknown model is never under-priced.
MOST_EXPENSIVE_PRICE = max(PRICING.values(), key=lambda p: (p.output, p.input))
