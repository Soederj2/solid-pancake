# solid-pancake-ai

A playground for AI agent experiments. It contains two things:

- **`taskdag`**: a CLI that splits a prompt into a DAG of subtasks, routes each subtask to the cheapest Claude model that can handle it, runs them in parallel under a hard budget cap, and synthesizes one answer.
- **`agent/`**: a plain-Markdown framework for agent roles, skills, workflows, and memory (short-term, long-term, episodic) that any coding agent can follow. It starts at [`AGENTS.md`](AGENTS.md).

## Why I built this

It started with a simple question: does every prompt really need the biggest, most expensive model? Most requests mix hard parts with easy ones, so I wanted to break a prompt into pieces and send each piece to the cheapest model that could handle it.

That question led to the next one. Once a single prompt fans out into a dozen or more model calls, what stops one run from quietly burning through my API budget? So taskdag adds up the worst case before it runs anything, and refuses to start if that's over the cap.

Then I wanted agents that remember. An agent forgets everything when a session ends, so I borrowed the way human memory is usually described and rebuilt it out of plain Markdown files:

- **Working memory** (`stm/`) is a scratchpad for the task at hand: messy, short-lived, and cleared at the end of the session.
- **Long-term memory** (`ltm/`) holds durable facts and lessons, one per file.
- **Episodic memory** (`episodic/`) is a dated diary of what happened, for "what did we try last time?"
- **Consolidation** happens at shutdown. Like sleep sorting the day's experiences, the agent decides which notes are worth keeping and promotes only those to long-term memory. Wrong memories get pruned.

Storing memories turned out to be the easy part; finding the right one is the hard part. People don't scan everything they know. A cue like a smell or a name pulls up the matching memories. So I applied the same idea with indexing: every memory carries tags, and a script builds a tag index that ranks memories by how many cues they match, without opening the memories themselves. `recall` then pulls the best matches into working memory, the way a cue brings a memory to mind. The `taskdag-run` skill shows the whole loop: learn something on one run, consolidate it, and recall it on the next.

So this repo is my playground for AI routing, cost control, agent orchestration, harnesses, and memory systems. I built each piece to understand it.

## taskdag

```
prompt ─► planner (Opus) ─► DAG of 2–8 subtasks
                              │
                              ▼
               Jev router: model + effort per subtask
                              │
                              ▼
        workers run in parallel (Haiku / Sonnet / Opus)
                 each output checked by guardrails
                              │
                              ▼
                   synthesis (Opus) ─► answer
```

**Cost and safety controls:**

- **Budget preflight.** After planning, taskdag computes the worst-case cost of the whole run and refuses to execute if it exceeds `--budget` (default $0.50).
- **Per-call reservation.** Every model call reserves its worst-case cost before it is sent, then settles to the actual cost, so concurrent calls can't overshoot the cap together.
- **Guardrails.** Prompts, subtask outputs, and the final answer are scanned for credential-shaped strings and the values of your API-key env vars. Each subtask output is also checked by a cheap Haiku judge (disable with `--no-judge`). Every check fails closed and stops the run.
- **Tracing and metrics.** Every run writes `runs/<run_id>.jsonl` and prints cost, tokens, latency, routing, and guardrail results.

Routing uses [TypeSafe](https://typesafe.ai)'s Jev model. Jev is optional: without `typesafe-sdk` or `TYPESAFE_API_KEY`, every subtask goes to Sonnet at medium effort.

### Quickstart

Requires Python 3.11+ and an Anthropic API key.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add ANTHROPIC_API_KEY (and optionally TYPESAFE_API_KEY)

# See the plan, routing, and worst-case cost. Spends only the planner call (plus Jev, if configured).
python -m taskdag "Compare three approaches to rate limiting a public API" --plan-only

# Run it for real
python -m taskdag "Compare three approaches to rate limiting a public API"
```

| Flag | Default | |
|---|---|---|
| `--plan-only` | off | Plan, route, and estimate cost; don't execute |
| `--budget USD` | `0.50` (or `$TASKDAG_BUDGET_USD`) | Hard cap per run |
| `--max-output-tokens N` | `4000` | Per call, including thinking |
| `--concurrency N` | `4` | Parallel subtasks |
| `--no-judge` | off | Skip the LLM output judge |
| `--trace-dir DIR` | `runs/` | Where traces go |

Exit codes: `0` ok, `1` subtask or model-call failure, `2` guardrail failed, `3` budget cap hit.

The routable models and their descriptions (which Jev uses as its decision criteria) are in [`taskdag/models.py`](taskdag/models.py), along with the price table used for budgeting.

> Traces in `runs/` contain your full prompts and model outputs. `runs/` is gitignored.

## Agent framework

```
agent/
├── agents/      roles (orchestrator, coder)
├── skills/      how-to packages, one folder per skill
├── workflows/   multi-step procedures chaining agents and skills
├── rules/       guardrails every agent follows
├── tools/       registry of tools agents may call
├── memory/
│   ├── stm/       working memory for the current session
│   ├── ltm/       durable facts, one per file
│   └── episodic/  dated session summaries
└── scripts/memory_index.py   builds the indexes, queries and recalls by tag
```

Point your coding agent at [`AGENTS.md`](AGENTS.md); it defines the boot and shutdown sequences. Full docs are in [`agent/README.md`](agent/README.md).

### Your memory stays private

Everything you or your agent add under `agent/memory/` is **gitignored**. Only templates, READMEs, and `example-*.md` demo files are tracked. The indexes (`ltm/INDEX.md`, `TAGS.md`) are generated locally, so even entry titles never get committed.

### Demo: the skill/memory chain

The repo ships with a worked example of an agent using a skill that reads and writes memory:

| File | Role in the chain |
|---|---|
| [`agent/skills/taskdag-run/SKILL.md`](agent/skills/taskdag-run/SKILL.md) | The skill: recall → plan-only → approve → run → record → promote |
| [`agent/workflows/taskdag-run.md`](agent/workflows/taskdag-run.md) | The same chain as a workflow across agents |
| [`agent/memory/ltm/example-*.md`](agent/memory/ltm/) | Two lessons, tagged `taskdag`, that the skill recalls |
| [`agent/memory/episodic/example-*.md`](agent/memory/episodic/) | The (illustrative) session those lessons came from |

Try it without spending anything:

```bash
python agent/scripts/memory_index.py build              # generate ltm/INDEX.md and TAGS.md
python agent/scripts/memory_index.py query taskdag cost # rank memories by matching tags
python agent/scripts/memory_index.py recall taskdag     # copy the top matches into STM
cat agent/memory/stm/current.md                         # see the "Recalled from LTM" section
```

An agent following the skill would then run `--plan-only`, show you the cost, and at the end write its own episode and promote any new `taskdag` lesson. Next session, `recall taskdag` would find that lesson too.

## Development

```bash
python -m unittest      # offline: no API keys or network needed
```

## License

[MIT](LICENSE)
