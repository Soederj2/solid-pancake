---
name: tools
description: Registry of tools agents may call. Agents list tools by name in their frontmatter.
type: tool
---

# Tool registry

| Name | What it does | Notes / limits |
|---|---|---|
| `read` | Read files in the repo | — |
| `write` | Create or edit files | Read before overwriting |
| `shell` | Run shell commands | No destructive commands without approval |
| `search` | Search the codebase or web | Cite sources for web results |

<!-- Add a row per tool. For complex tools, add `tools/<name>.md` with full usage. -->
