---
name: epicenter-impact-analysis
description: Use before editing, refactoring, renaming, or deleting a Python function, method, or class — or when asked "what breaks if I change X", "is this safe to refactor", "what calls this", "what tests cover this", or "what's safe to delete" — to check real call-graph impact instead of guessing from grep.
---

# Epicenter: Python impact analysis

Epicenter parses a Python codebase into a call graph and answers, from that
graph rather than text search, what depends on a symbol, what it depends on,
which tests reach it, what historically changes alongside it, and what
nothing reaches at all. It runs as an MCP server exposing those queries as
tools.

## Setup

Add the server once per project (`uvx` fetches `epicenter-mcp` from PyPI on
demand, no separate install step):

```bash
claude mcp add epicenter -- uvx epicenter-mcp
```

Or add it to `.mcp.json` by hand:

```json
{
  "mcpServers": {
    "epicenter": {
      "command": "uvx",
      "args": ["epicenter-mcp"]
    }
  }
}
```

If `uv` isn't available, `pip install epicenter-mcp` and use
`"command": "epicenter-mcp"` instead of `uvx`/`["epicenter-mcp"]`.

Before the first query in a project, index it:

```
index_codebase(path="/absolute/path/to/repo")
```

Re-run `index_codebase` after a significant batch of edits — results come
from the last indexed snapshot, not live source. With only one codebase
indexed, every other tool's `codebase` argument can be omitted; pass it when
more than one is indexed.

## When to call which tool

- **Before editing, renaming, or deleting a symbol** — call `impact_of(symbol)`.
  It walks the call graph backwards and lists direct and indirect callers
  (including ones plain grep would miss — renamed references, inherited
  overrides, calls resolved through a variable's inferred type), ranked by
  distance then fan-in, each flagged `[HIGH FAN-IN]` or `[UNTESTED]` as
  relevant.
- **Not sure of the exact qualified name** — call `find_symbol(query)` first,
  then feed the match into `impact_of` / `dependencies_of`.
- **Before touching unfamiliar code** — call `dependencies_of(symbol)` to see
  what it relies on, instead of reading whole files.
- **Deciding whether a change is covered** — call `test_coverage(symbol)`.
  This reports reachability only: a passing test that reaches the symbol
  isn't guaranteed to assert anything about it.
- **Planning a change to something with no obvious callers** — call
  `change_coupling(symbol)` to see what else historically changes in the
  same commits (catches coupling with no code path at all — e.g. a config
  key and the code reading it). This needs git history mined first, via the
  CLI (`epicenter history <path>`), not an MCP tool; if it hasn't been run,
  the tool says so.
- **Looking for removal candidates** — call `dead_code()` to list symbols no
  entrypoint or test reaches.

## Acting on the output

- Before editing a symbol, always call `impact_of` first. If it reports
  affected symbols, especially ones marked `[HIGH FAN-IN]` or `[UNTESTED]`,
  say so explicitly before proceeding — don't silently edit past it.
- `[UNTESTED]` dependents are the riskiest part of a change: no existing test
  will catch a regression there, so flag them and suggest adding coverage or
  testing manually.
- "Nothing in this codebase depends on it" from `impact_of`, or an empty
  `dead_code` candidate not showing up, is a real finding, but resolution is
  heuristic — treat an absence of reported callers as weaker evidence than a
  reported caller (see Don't, below).
- Treat `dead_code()` results as candidates for review, not a deletion list —
  confirm manually before removing anything it lists.

## Don't

- Don't delete something just because `dead_code()` lists it — confirm by
  reading the code first; an unresolved caller makes live code look dead.
- Don't treat "no callers found" from `impact_of` as a guarantee of safety.
  Resolution is heuristic and errors toward under-reporting — a reported
  caller is reliable, "nothing depends on this" is the answer to distrust.
- Don't expect it to see: non-Python code, dynamic dispatch through
  `getattr`/string-built attribute names, duck typing, containers
  (`handlers = [Foo()]` then `handlers[0].run()`), unannotated indirection
  (`get_connection().execute()` with no return type), or variables whose
  type is reassigned mid-function.
- Don't call `change_coupling` expecting it to work out of the box — it
  needs `epicenter history <path>` run via the CLI first, and needs enough
  commit history to be meaningful; a handful of commits will pair things
  that merely happened to travel together.
- Don't use this on non-Python projects or expect it to analyse anything
  outside the indexed path.
- Don't skip re-indexing after a large edit and then trust the results —
  they reflect the last `index_codebase` call, not current source.
