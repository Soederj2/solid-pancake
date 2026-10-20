# Agent framework

A file-based framework for defining agents, their capabilities, and their memory.
Everything is Markdown with YAML frontmatter so it is readable by humans and any agent runtime.

## Layout

| Path | Purpose | Lifetime |
|---|---|---|
| `agents/` | Role definitions: identity, goals, allowed tools/skills | Permanent |
| `skills/` | Reusable how-to packages, one folder per skill with a `SKILL.md` | Permanent |
| `workflows/` | Multi-step procedures that chain agents and skills | Permanent |
| `tools/` | Registry of tools agents may call, with usage notes | Permanent |
| `rules/` | Guardrails and conventions every agent must follow | Permanent |
| `memory/ltm/` | Long-term memory: durable facts, preferences, decisions | Persists across sessions |
| `memory/stm/` | Short-term / working memory for the current task | One session (gitignored) |
| `memory/episodic/` | Dated summaries of past sessions | Append-only log |

## Frontmatter convention

Every definition file starts with:

```yaml
---
name: kebab-case-slug        # unique within its folder
description: one line        # used to decide relevance without reading the body
type: agent | skill | workflow | tool | rule | ltm | stm | episode
---
```

Files starting with `_` (e.g. `_template.md`) are templates and are never loaded as live definitions.

## Memory model

```
 observe ──► STM (working notes) ──► end of session ──► LTM (if durable)
                                              └────────► episodic (always)
```

- **STM** holds the goal, plan, progress, and scratch notes for the task at hand. Cheap, messy, disposable.
- **LTM** holds one fact per file, indexed in `ltm/INDEX.md`. Only promote things that will matter next time and are not already recorded in code or git history.
- **Episodic** holds what happened and when. Useful for "what did we try last time?"

See `skills/memory-management/SKILL.md` for the exact rules.

## Adding things

- New agent: copy `agents/_template.md`.
- New skill: copy `skills/_template/` to `skills/<name>/`.
- New workflow: copy `workflows/_template.md`.
- New tool: add a row to `tools/README.md`.
