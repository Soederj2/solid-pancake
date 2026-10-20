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
    # COMMENTING OUT DUE TO COST.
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
