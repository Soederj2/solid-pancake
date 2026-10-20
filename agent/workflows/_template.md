---
name: workflow-name
description: One line on what this workflow accomplishes.
type: workflow
trigger: manual            # manual | on-request | schedule
---

# <Workflow name>

## Inputs
- ...

## Steps
| # | Agent | Skill / tool | Action | Output |
|---|---|---|---|---|
| 1 | orchestrator | — | Plan and write to STM | plan |
| 2 | coder | — | Implement | diff |
| 3 | orchestrator | memory-management | Summarize, promote to LTM | episode |

## Done when
- Clear completion criteria.
