# 🌐 Epicenter

**Name a symbol. See everything that shakes.**

[![PyPI](https://img.shields.io/pypi/v/epicenter-mcp)](https://pypi.org/project/epicenter-mcp/)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![MCP](https://img.shields.io/badge/MCP-server-8A2BE2)
![Tests](https://img.shields.io/badge/tests-108-brightgreen)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Status: works, no major features planned.** I tested whether it helps an AI coding assistant and it didn't, so I now only fix gaps I find by running it on real code. See [Does it help an AI assistant?](#-does-it-help-an-ai-assistant) below.
>
> **PyPI is behind this repository.** It still has 0.1.0, without the `src/` layout, re-export and Django fixes described here. [Install from source](#from-source) to get them.

Epicenter parses a Python codebase into a dependency graph, then walks that graph *backwards* to answer the question developers actually ask before touching code:

> **"If I change this, what breaks?"**

It finds indirect callers that text search cannot see, tells you which of them no test reaches, and exposes all of it over [MCP](https://modelcontextprotocol.io) so AI coding assistants can consult real structure instead of inferring it from grep.

### At a glance

- **Published on PyPI** as [`epicenter-mcp`](https://pypi.org/project/epicenter-mcp/). One command adds it to Claude Code: `claude mcp add epicenter -- uvx epicenter-mcp`.
- **Impact analysis, test reachability, dead code, and change coupling mined from git history**, all from one static call graph built with Python's `ast`.
- **Tested on real code it wasn't written for:** pydantic, networkx, the MCP SDK and Plane's Django backend. Indexing networkx (580 files, 8,337 symbols) takes about 3.5 s.
- **Dead-code false positives cut from 581 to 7 on networkx**, by handling the ways frameworks call code without a visible call edge.
- **108 tests**, nearly all regressions for bugs found by running it on other people's code.
- **Benchmarked against plain Claude** on 10 real refactoring commits. It made no difference to the outcome, and the test exposed two bugs that are now fixed in this repository.

---

## Why this exists

The bet was that AI coding assistants reason about repository structure by searching text and guessing, so they would miss indirect callers, inherited overrides, and cross-module chains. A parsed call graph doesn't: it knows that editing `fetch_graph_data` reaches `CuriosityEngine.__init__` two hops away, and it can show the chain.

The graph does what it says. Whether an assistant needs it turned out to be a different question; [the benchmark](#-does-it-help-an-ai-assistant) answers it.

---

## 🚀 Quick start

```bash
pip install epicenter-mcp
```

Index a codebase, then ask:

```bash
epicenter index /path/to/repo
epicenter impact save_user
```

With more than one codebase indexed, name which to query: `--realm /path/to/repo`.

```
Changing db.save_user could affect 5 symbol(s):

  ── directly ──
    api.create_account  (function, 3 dependents)  [UNTESTED]
  ── 2 hops away ──
    web.signup_handler  (function, 0 dependents)
      via web.signup_handler <- api.create_account <- db.save_user

  1 of 5 affected symbol(s) have no test reaching them.
```

| Command | Answers |
|---|---|
| `impact <symbol>` | What breaks if this changes |
| `deps <symbol>` | What this relies on — the code to read first |
| `coverage <symbol>` | Which tests reach it |
| `coupling <symbol>` | What historically changes alongside it |
| `dead` | Symbols no entrypoint or test can reach |
| `find <query>` | Look up a symbol's qualified name |
| `index <path>` | Parse a codebase into the graph |
| `history [path]` | Mine git history for change coupling |
| `stats` | Graph size, entrypoints, tests, coverage, unresolved calls |

### From source

For the fixes that aren't on PyPI yet:

```bash
git clone https://github.com/mayankbhojwani/epicenter-MCP
pip install ./epicenter-MCP
```

### From Claude Code

One command, no install step — `uvx` fetches and runs it from PyPI on demand:

```bash
claude mcp add epicenter -- uvx epicenter-mcp
```

Or add it to `.mcp.json` in any project by hand:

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

(No `uv`, or installed from source? Use `"command": "epicenter-mcp"` with no `args`, after `pip install epicenter-mcp` or the source install above.)

Restart Claude Code and approve the server, then ask in plain language: *"what breaks if I change fetch_graph_data?"*

Tools: `impact_of`, `test_coverage`, `change_coupling`, `dead_code`, `dependencies_of`, `find_symbol`, `index_codebase`, `list_codebases`.

---

## 🏗️ Architecture

```mermaid
graph TD
    Src[Python source tree] -->|two-pass AST walk| PL[Parser - pipeline]
    PL -->|nodes, edges, roles| DB[(SQLite cache - database)]
    Git[(git history)] -->|co-change - cochange| DB
    DB --> IM[Dependency graph - graph]
    IM --> Q[impact / coverage / dead / coupling]
    Q --> MCP[MCP server - mcp_server]
    Q --> CLI[epicenter CLI]
    MCP -->|tools| AI[Claude Code / any MCP client]
    DB --> EG[Path ranking - engine.py]
    EG --> UI[Streamlit workbench - app.py]
```

| Module | Role |
|---|---|
| [`epicenter/pipeline.py`](epicenter/pipeline.py) | Two-pass AST parser. Symbols, call resolution, role detection. |
| [`epicenter/database.py`](epicenter/database.py) | Realm-scoped SQLite cache. |
| [`epicenter/graph.py`](epicenter/graph.py) | Dependency graph and the impact/coverage/reachability queries. |
| [`epicenter/cochange.py`](epicenter/cochange.py) | Change coupling mined from git history. |
| [`epicenter/cli.py`](epicenter/cli.py) | Command line interface. |
| [`epicenter/mcp_server.py`](epicenter/mcp_server.py) | The queries as MCP tools. |
| [`epicenter/engine.py`](epicenter/engine.py) | Centrality-based path ranking (earlier direction, retained). |
| [`app.py`](app.py) | Streamlit workbench over `engine.py`. |

Everything ships inside the `epicenter` package. Its module names — `database`, `pipeline`, `engine` — are generic enough that installing them at the top level would shadow whatever else in a user's environment claims them.

### Developing on it

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest tests -q
```

---

## 🧠 How it works

### Dependency edges vs structural edges

The central distinction. An edge `A --calls--> B` means A depends on B, so a change to B propagates back to A. An edge `module --contains--> class` means no such thing — containment describes where code lives, not what relies on what.

Keeping both in one graph makes reachability leak: you hop from a method up into its file, then back down into an unrelated method, until every symbol appears connected to every other. Epicenter keeps them in **separate graphs**, and only `calls` / `inherits` / `imports` carry a change forward.

### Impact = reverse reachability

Multi-source breadth-first search over the reversed dependency graph. BFS (not DFS) so the recorded path is the *shortest* chain of blame. Querying a class also seeds from its methods, since changing a class means changing what it contains. Results rank by distance, then fan-in — a nearby symbol many things depend on is the more dangerous one.

### Call resolution

The parser tracks variable types well enough to resolve the patterns that defeat string matching:

```python
self.db = Database()   # learned in __init__
self.db.save(row)      # → store.Database.save

local = Database()
local.save(row)        # → store.Database.save

def handler(db: Database):
    db.save(row)       # → store.Database.save
```

Types come from constructor calls, parameter annotations, and annotated assignments. Class bodies are pre-scanned before their methods are visited, because a method using `self.db` may be defined above the `__init__` that creates it.

### Roots, and what static analysis cannot see

Coverage and dead code both need to know where execution starts. Epicenter treats as roots: `__main__` guards, module-level `main`/`cli`, tests, decorator-registered functions, and modules nothing imports but which have module-level code (Streamlit apps and scripts, which never write a `__main__` guard).

Getting dead code from noisy to useful meant handling four ways a framework invokes code with no call edge to show for it:

| Invisible call | How it's handled |
|---|---|
| `ast.NodeVisitor` dispatching to `visit_Call` | A class with an **external** base may have overrides its base calls |
| `@app.route`, `@mcp.tool`, `@pytest.fixture` | Any **non-inert** decorator means registration. Enumerating inert decorators is tractable; enumerating every framework's registering ones is not |
| `@property` read as an attribute | Descriptor decorators marked implicit |
| `Foo()` linking to `Foo`, never `Foo.__init__` | Reachability computed to a **fixpoint**, so a live class pulls in its dunders and whatever they call |

On this repository that took the dead list from 46 entries to 1. It is 3 today, and two of those are false positives: methods of `DjangoModels` in `pipeline.py` that the parser does call.

### Change coupling

Structure is not the only kind of dependency. Two functions that always change in the same commit are coupled even when neither calls the other — a config key and the code reading it, an encoder and its decoder, a schema writer and its reader. No edge exists to find, so no amount of parsing will surface them. History will.

`epicenter history` walks recent commits, maps each diff hunk onto the symbols defined in that file **at that commit** (not today's layout, which would attribute changes to whatever happens to sit at those lines now), and counts what moves together. Each change is attributed to the innermost symbol covering it, so editing one method does not implicate its whole class.

Coupling is reported as confidence — of the commits touching this symbol, the share that also touched the other — and pairs with no code path between them are flagged, because those are the ones structure cannot tell you about. On this repository, `save_code_graph_to_db` and `fetch_graph_data` come out at 100% with nothing calling anything: the write and read halves of one schema.

It is correlation, not dependency. It needs real history to say anything — a handful of commits will pair things that merely travelled together.

### Roots

Libraries need one more root. Their callers live outside the codebase entirely, so a package's `__init__.py` re-exports — its public surface — are treated as entrypoints. Without that, every public function in a library reads as dead.

---

## ⚠️ Known limitations

Resolution is heuristic, not a type checker. It is **incomplete, and errors run toward under-reporting**: a listed caller is reliable, but *"nothing depends on this"* is the answer to distrust.

Resolved: constructor assignments, parameter and return annotations, `X | None` unions, class-body annotations (dataclass, pydantic, attrs), `self` attributes and attributes read into locals, async methods and awaited calls, closures, class-qualified calls, callbacks and bound-method references, relative imports, package re-exports, and Django models named in strings (`ForeignKey("app.Model")`, `settings.AUTH_USER_MODEL`).

Not resolved:

- **Other names in strings** — Django's `include("app.urls")`, middleware settings, and Celery beat schedules. On Plane, 14 of 47 Celery tasks had no non-test caller in the graph, but 11 of those are scheduled by name in a string. Search for the name before calling a task dead.
- **Unannotated indirection** — `get_connection().execute()` where nothing declares a return type. An `Any` annotation carries no information either.
- **Containers** — `handlers = [Foo()]` then `handlers[0].run()`
- **Reassignment** — last-write-wins, so a variable changing type mid-function records wrong
- **Duck typing** — same ceiling
- **Runtime reflection** — `getattr(self, f'{key}_schema')` builds a method name from a string. Nothing static can follow it; pydantic's JSON-schema generator dispatches this way throughout.
- **Plugins loaded by path** — a mypy or pytest plugin named in a config file has no caller in the codebase at all.
- **A library's submodule API** — public surface is read from `__init__.py` re-exports. A symbol users import straight from a submodule (`from pydantic.v1.color import Color`) is indistinguishable from dead code without reading the docs. Treating every public submodule symbol as API would suppress almost everything and make the dead-code report useless, so it is left as-is.

Two more things to hold loosely:

- **Test coverage here means reachability**, not assertion. A test that reaches a symbol may not check anything about it. It is a floor on confidence, not a measure of it.
- **Dead code is a list of candidates**, never a delete list. An unresolved caller makes live code look dead.

`stats` reports **`unresolved_calls`** — call sites the parser could not tie to any symbol. Those targets are typed `unresolved` rather than filed as external libraries, so the size of the blind spot is visible instead of hidden.

Python only.

### Measured

| | This repo | A 2,700-line app | mcp SDK | pydantic | networkx | Plane backend |
|---|---|---|---|---|---|---|
| Files | 19 | 21 | 123 | 105 | 580 | 875 |
| Symbols | 267 | 126 | 1,407 | 2,300 | 8,337 | 6,845 |
| Dependency edges | 329 | 293 | 3,017 | 4,610 | 25,638 | 17,260 |
| Dead-code candidates | 3 | 3 | 39 | 229 | 7 | 355 |
| Index time | 0.3s | 0.3s | 0.6s | 0.8s | 3.5s | 2.6s |

This repo and [Plane](https://github.com/makeplane/plane)'s `apps/api` (commit `6f14055`) were measured with the current code. The mcp SDK, pydantic and networkx columns predate the Django model support, and the 2,700-line app predates 0.1.1. Plane's 355 candidates have not been checked by hand.

On Plane, resolving models named in strings raised the direct dependents found for `issue.py` from 81 to 87 of 87, and for `user.py` from 63 to 83 of 84.

The dead-code numbers started far higher: 25 on the application, 581 on networkx. Each round of checking the false positives by hand exposed a distinct gap — callbacks passed but never called, return annotations, relative imports, a package losing its own name, and same-module inheritance building its edge from the import map alone. Running it against code I didn't write found far more than self-analysis ever did.

Dynamic dispatch is handled rather than conceded. A method whose name is called on a receiver that could not be typed — `registry[key](...).solve()` — is treated as live, and so are subclass overrides of any live method, since calling a base method runs whichever override the instance carries. Neither invents a dependency edge: the call is real but its destination is genuinely unknown, and corrupting impact analysis to tidy up a different report would be the wrong trade.

The 7 that survive on networkx are backend-interface methods and test helpers reached by machinery no parser can follow.

---

## 🔬 Does it help an AI assistant?

I took 10 real refactoring commits from attrs, rich, Werkzeug, networkx, httpx and Click, such as renaming a class, moving a module, or replacing a helper used across a package. For each one, a fresh Claude agent got the same task twice, once with Epicenter and once without. Each attempt was graded with the project's own tests from the real commit, plus a check that the requested change was actually made. The tasks, prompts and scoring rules were fixed before any attempt ran.

| | Without Epicenter | With Epicenter |
|---|---|---|
| Tasks passed | 9 of 10 | 9 of 10 |
| Tokens | 862k | 916k (+6%) |
| Time | 10.2 min | 11.7 min (+15%) |
| Tool calls | 67 | 78 |

Both arms failed the same task, on a test that expects the output of a bug upstream left behind; both agents fixed the bug. One run each, so the cost differences may be noise, but there is no sign of a benefit.

**Why it didn't help.** On well-known libraries with clear instructions, plain text search already finds the callers, and the model did not miss any. These were also the cases where a call graph has the least to add. Large unfamiliar codebases, vague requests and weaker models were not tested.

**What it found instead.** Epicenter itself had two bugs on this code, both fixed in this repository but not yet on PyPI:

- A name imported through a package's `__init__` was linked to the package path, where no symbol exists, so its callers vanished. For Werkzeug's `ETags` it reported 3 affected modules and missed every module that used the class directly.
- `src/` layouts were only recognised when `pyproject.toml` declared them, which Flit, `setup.py` and setuptools' defaults don't do. Six of the ten repositories were indexed under the wrong names.

Fixing them roughly doubled the dependency edges found on networkx, Werkzeug and Click. Running it against real code found more than self-analysis ever did, again.

---

## 🧪 Tests

```bash
pytest tests -q
```

108 tests covering call resolution, storage, impact queries, reachability, package layout, dynamic dispatch, Django model strings, and history mining. Nearly all are regressions for bugs found by running Epicenter against real code — the realm-collision data loss, closures collapsing into one node, relative imports never resolving, a package losing its own name, and each framework-dispatch false positive in the dead-code list.

---

## 📄 License

MIT — see [LICENSE](LICENSE).

---

## 🛠️ Stack

Python 3.10+ · NetworkX · SQLite · `ast` · MCP SDK · Streamlit (workbench only)

---

## 🗺️ Ideas not pursued

Left here for anyone who picks it up. Test whether someone wants each one before building it.

- **Diff blast radius:** impact across a branch or PR, posted as a review comment. This one helps a human reviewer and doesn't depend on beating an assistant at search.
- **Context packing:** the smallest token-budgeted set of definitions needed to change a symbol.
- **Real name resolution:** delegate to `pyright` for what heuristics cannot reach.
- **Subsystem detection:** community detection on the module graph, rendered as Mermaid.

---

## 📜 Project history

This began as a Wikipedia "rabbit hole" explorer, became a codebase path-finder that ranked routes by centrality and "serendipity," and is now Epicenter.

The path-ranking framing didn't survive contact with the problem — its own worked example returned four suggestions with identical scores, three terminating in `range`, `enumerate`, and `set`. Serendipity is a *recommender-systems* metric: wandering is the point on Wikipedia, but nobody wants to wander their codebase. They want a specific answer to a specific, anxious question.

The graph was worth keeping. The objective on top of it was not. `engine.py` and `app.py` retain the older direction and still run.

Epicenter's own objective then met the same test. Benchmarked on real refactors, it answered its question correctly but didn't change what an AI assistant got right, so big features stop here. What continues is running it on real projects and fixing what that exposes.
