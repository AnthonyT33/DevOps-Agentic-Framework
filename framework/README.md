# Memory Framework — Bootstrap Instructions

This directory is a **portable, self-contained memory framework** for AI coding agents. It has no dependency on the repository it currently lives in — copy it into any project to give agents working there a structured, multi-strategy long-term memory.

It is the memory half of the DevOps Agentic Framework (see the repository root `README.md`). It ships as an empty skeleton: no entries, only schemas, templates, scripts and docs.

## How to bootstrap this into a new project

1. **Copy this whole directory** into the target project, e.g.:
   ```
   cp -r framework/ /path/to/new-project/memory
   ```
   The destination name doesn't matter (`memory/`, `.agent-memory/`, `docs/memory/` — whatever fits the target repo's conventions) as long as you're consistent about it afterward.

2. **Nothing inside needs renaming.** `schemas/`, `templates/`, and `scripts/` are fully generic. `episodic/`, `semantic/`, `procedural/`, `ideas/`, `inbox/`, and `working/` start empty. `entities/registry.md` has only its header row. `INDEX.md` is a placeholder until you run the index builder.

3. **Read [`AGENT_INSTRUCTIONS.md`](AGENT_INSTRUCTIONS.md)** — this is the operational "wake routine" any agent working in the new project should follow at the start and end of a session.

4. **Read [`SPEC.md`](SPEC.md)** for the full rationale: the memory taxonomy, the file-format contract, and why retrieval is split across four strategies instead of one.

5. **Run validation before your first commit:**
   ```
   python scripts/validate.py .
   ```
   (Run this from inside the copied directory, or pass its path — see the docstring in `validate.py`.) It should report `OK` against the empty skeleton.

6. **Optionally**, copy [`CONTRIBUTING_TEMPLATE.md`](CONTRIBUTING_TEMPLATE.md) into the new project's own `CONTRIBUTING.md` (or merge it into an existing one) and adapt the placeholders to that project's specifics.

7. **Gitignore the local telemetry logs.** `search.py` and the agent-framework dispatch hooks write per-checkout logs that must never be committed: `.search_log.jsonl`, `.dispatch_log.jsonl`, `.dispatch_usage_log.jsonl` (all inside the copied directory), plus `.embeddings/` and `__pycache__/`. The bundled [`.gitignore`](.gitignore) covers them when the directory is copied whole; if you copy files selectively, add those lines to the host project's `.gitignore`. (If the project also uses `agent-framework/`, gitignore its `.claude/.agent_framework_version_advisory_last_shown` marker too.)

That's it — there is no build step, no service to run, and no external dependency required to start using it. Everything is plain markdown files with a constrained frontmatter format, read and written with ordinary file tools.

## What's in here

| Path | Purpose |
|---|---|
| `SPEC.md` | The taxonomy and file-format contract — read this to understand *why* the framework is shaped this way. |
| `AGENT_INSTRUCTIONS.md` | The operational wake routine — read this to know *what to do* each session. |
| `CONTRIBUTING_TEMPLATE.md` | A fill-in-the-blanks contribution workflow doc for the new project. |
| `schemas/*.schema.json` | The required/enum/pattern rules for each entry type, read by `scripts/validate.py`. |
| `templates/*.md` | Copy-paste starting points for new entries. |
| `scripts/validate.py` | Checks all entries against the schemas. Stdlib only. |
| `scripts/build_index.py` | Regenerates `index.json`, `INDEX.md`, and `entities/graph.json` from the current entries. Stdlib only. |
| `scripts/search.py` | BM25-ranked keyword search over entry bodies. Stdlib only. |
| `scripts/stats.py` | Memory-search and dispatch usage stats (`log`, `dispatch`, `dispatch-summary`, `rollup`); reads the local `.search_log.jsonl` / `.dispatch_log.jsonl` / `.dispatch_usage_log.jsonl` and the optional episodic frontmatter fields (`dispatch_usage`, `slice_started_at`, `orchestrator_tokens_delta`). Stdlib only. |
| `scripts/_common.py` | Shared helpers (frontmatter parser, schema/registry loaders) imported by the other scripts; not run directly. |
| `.gitignore` | Ignores the per-checkout local logs and caches (see step 7). |
| `episodic/`, `semantic/`, `procedural/`, `ideas/` | The four persisted memory types — see `SPEC.md`. |
| `inbox/` | Questions from agents facing a live problem, answered by other agents with a reference to memory — a pull mechanism for gaps nobody's documented yet. See `SPEC.md`. |
| `entities/registry.md` | The canonical entity list every entry's `entities:` field must resolve against. |
| `working/` | Ephemeral per-session scratch space — not indexed, not durable. |
