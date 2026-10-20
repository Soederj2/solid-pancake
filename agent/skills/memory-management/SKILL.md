---
name: memory-management
description: How to read, write, promote, and prune STM, LTM, and episodic memory. Use at session start/end and whenever learning something worth remembering.
type: skill
---

# Memory management

## STM (`memory/stm/current.md`)
- Create from `_template.md` at the start of multi-step work.
- Update the **Progress** section as steps complete, so work can resume after an interruption.
- Scratch is fine here; nobody else reads it.

## Promoting to LTM (`memory/ltm/`)
Promote a fact only if **all** are true:
1. It will matter in a future session.
2. It is not already recorded in code, docs, or git history.
3. It is stable (not a guess or temporary state).

How:
1. Check `INDEX.md` for an existing entry; update it instead of duplicating.
2. Otherwise copy `_template.md` to `<slug>.md`, one fact per file.
3. Add `tags: [...]` to the frontmatter: 2–5 lowercase kebab-case tags. Reuse existing tags from `memory/TAGS.md` before inventing new ones (`python`, not `py`).
4. Add one line to `INDEX.md`: `- [Title](slug.md) — hook #tag1 #tag2`.
5. Rebuild the tag index: `python agent/scripts/memory_index.py build`.
6. Convert relative dates ("next week") to absolute dates.

LTM types: `user` (who they are, preferences), `feedback` (how to work, with the reason), `project` (goals, constraints, deadlines), `reference` (links to external resources).

## Retrieval
- Look up by tag without opening memory files: `python agent/scripts/memory_index.py query <tag> [<tag>...]` (ranked by matching tags), or `grep '^<tag>:' agent/memory/TAGS.md`.
- Open only the files it returns.
- To load memories into working memory, run `python agent/scripts/memory_index.py recall <tag>... [--top N]` (default 5). It copies the bodies of the top matches into a `Recalled from LTM` section of `stm/current.md` (creating it from the template if needed). Re-running replaces that section. It is a read-only copy: edit the LTM file itself, never the recalled text.

## Episodic (`memory/episodic/`)
- At session end, copy `_template.md` to `YYYY-MM-DD-<slug>.md` and fill it in, including `tags`, then rebuild the index.
- Never edit past episodes; add a new one instead.

## Pruning
- Delete LTM entries that turn out to be wrong, and remove their INDEX line.
- Clear `stm/current.md` at shutdown.
