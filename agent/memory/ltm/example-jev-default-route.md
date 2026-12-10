---
name: example-jev-default-route
description: Without Jev configured, every taskdag subtask goes to Sonnet at medium effort.
type: reference
tags: [taskdag, jev, routing, example]
created: 2026-12-10
---

If `typesafe-sdk` isn't installed or `TYPESAFE_API_KEY` isn't set, taskdag prints `! Jev unavailable (...)` and routes every subtask to `sonnet` / `medium` (`DEFAULT_ROUTE` in `taskdag/router.py`). Route events in the trace then have `source: "default"`; a Jev error on one subtask gives `source: "jev-error"`.

**How to apply:** If a routing table shows all-Sonnet, check the route source before concluding Jev chose it.
