# AGENTS.md

Entry point for any AI agent working in this repo. Read this first.

## Boot sequence

1. Read `agent/rules/core.md` — non-negotiable rules.
2. Run `python agent/scripts/memory_index.py build`, then read `agent/memory/ltm/INDEX.md` — durable knowledge; open only the entries relevant to the task. To find entries by topic, run `python agent/scripts/memory_index.py query <tag>...`. (Both indexes are generated and gitignored, as are your own memory files.)
3. Read `agent/memory/stm/current.md` if it exists — resume in-progress work. Otherwise copy `agent/memory/stm/_template.md` to `current.md`.
4. Pick your role from `agent/agents/` (default: `orchestrator.md`).
5. Load skills from `agent/skills/` only when a task matches a skill's `description`.

## Shutdown sequence

1. Promote anything durable from STM to LTM (see `agent/skills/memory-management/SKILL.md`).
2. Write a dated summary to `agent/memory/episodic/`.
3. Clear `agent/memory/stm/current.md`.

Full framework docs: `agent/README.md`.
