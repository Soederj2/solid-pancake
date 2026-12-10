---
name: taskdag-run
description: Run a prompt through the taskdag pipeline without overspending. Use when asked to run, test, or cost out a prompt with `python -m taskdag`.
type: skill
---

# Run taskdag

Demo skill: it shows the full memory chain (recall from LTM, work in STM, write an episode, promote a lesson). See "Demo: the skill/memory chain" in the root `README.md`.

## When to use
- The user asks to run a prompt through taskdag, or to see what one would cost.

## Steps
1. **Recall.** Load what past sessions learned about taskdag into working memory:
   ```bash
   python agent/scripts/memory_index.py recall taskdag
   ```
   Read the `Recalled from LTM` section of `agent/memory/stm/current.md` and follow it.
2. **Plan only.** Run `python -m taskdag "<prompt>" --plan-only`. This makes the planner call (and Jev calls, if configured) but executes no subtasks.
3. **Check the preflight.** Note the routing table and the `Worst-case cost` line in STM under **Progress**. If the worst case is over the cap, stop and show the user the largest items. Never raise `--budget` without their approval (core rule 1: spending money).
4. **Run.** With approval, run the same command without `--plan-only`.
5. **Record.** Copy the metrics summary and the trace path (`runs/<run_id>.jsonl`) into STM.
6. **Shutdown.** Write an episode to `agent/memory/episodic/` tagged `taskdag`. If you learned something durable (it will matter next time and is not in the code), promote it to LTM with tag `taskdag` so step 1 finds it next time, then run `python agent/scripts/memory_index.py build`.

## Examples
- "What would it cost to run 'compare three sorting algorithms'?" → steps 1–3 only; report the worst case and routing.
- "Run it" after a plan-only check → steps 4–6.

## Pitfalls
- Exit code `3` means the budget cap was hit; `2` means a guardrail failed. Both print a red banner on stderr. Don't retry blindly; read the banner.
- Traces in `runs/` contain the full prompt and outputs. Never paste them anywhere public.
