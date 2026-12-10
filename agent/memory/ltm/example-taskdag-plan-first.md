---
name: example-taskdag-plan-first
description: Always run taskdag with --plan-only before a real run.
type: feedback
tags: [taskdag, cost, example]
created: 2026-12-10
---

Run `python -m taskdag "<prompt>" --plan-only` before any real run, and show the user the worst-case cost and routing table before executing.

**Why:** `--plan-only` spends only the planner call (under ~$0.10 at default settings) and prints the worst-case cost of the full run. Without it, any run whose worst case fits under the `--budget` cap executes straight away, so the user never sees the cost first.
**How to apply:** Treat plan-only as the default first step. Ask before running for real or raising `--budget`.
