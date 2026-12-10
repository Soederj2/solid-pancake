---
name: taskdag-run
description: End-to-end taskdag run that reads and writes agent memory. The demo of how agents, skills, and memory chain together.
type: workflow
trigger: on-request
---

# taskdag run

## Inputs
- A prompt to run.
- Optional budget (default $0.50).

## Steps
| # | Agent | Skill / tool | Action | Output |
|---|---|---|---|---|
| 1 | orchestrator | memory-management | Boot; create `stm/current.md`; `recall taskdag` | Recalled lessons in STM |
| 2 | orchestrator | taskdag-run | `--plan-only`; log the plan and worst case in STM | Plan + cost estimate |
| 3 | orchestrator | — | Show the user the cost; get approval | Go / no-go |
| 4 | orchestrator | taskdag-run | Real run; log metrics and trace path in STM | Answer + trace |
| 5 | orchestrator | memory-management | Write an episode; promote durable lessons tagged `taskdag`; `build` | Episode, updated LTM |

## Done when
- The user has the answer (or a cost estimate they declined), an episode exists, and any new lesson can be found by `recall taskdag` next session.
