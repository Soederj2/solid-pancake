---
name: example-2026-12-10-taskdag-first-run
description: Example episode (illustrative) showing how a taskdag session is logged and a lesson promoted.
type: episode
tags: [taskdag, cost, example]
date: 2026-12-10
agent: orchestrator
---

> This is a sample episode that ships with the repo to show the format. Your own episodes are gitignored.

## Task
Run "Write a migration plan from REST to gRPC for a three-service app" through taskdag.

## What happened
- Used skill `taskdag-run`. `recall taskdag` returned nothing yet (first session).
- Ran the prompt directly. The plan had 8 subtasks, all `sonnet / medium` because Jev wasn't configured. The preflight worst case was above the $0.50 cap, so the run stopped with exit code 3 before executing any subtask.
- The user hadn't seen a cost estimate before the run started; had the worst case been under the cap, it would have executed straight away.
- User approved `--budget 1.00`; the run finished and the trace landed in `runs/`.

## Outcome
Done after one budget increase, approved by the user.

## Lessons
- Run `--plan-only` first so the user sees the cost before anything executes. Promoted to LTM: `example-taskdag-plan-first.md`.
- All-Sonnet routing meant Jev was off, not that Jev chose Sonnet. Promoted: `example-jev-default-route.md`.
