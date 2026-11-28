# AGENTS.md

Canonical instructions for any agent working in this repository. Other tools' instruction files point here.

## What this repo is

A tool-agnostic template for agent memory and a multi-agent workflow. Read [`README.md`](README.md) ("For agents") if your task is to build the system in another project. The rest of this file applies when you are editing this repository itself.

## Layout

- `framework/`: the memory system template (schemas, templates, scripts, docs). Ships empty.
- `agent-framework/`: agent roles, hook scripts, skills, templates.
- `VERSION`: single semver for both parts.

## Rules

1. **No memory entries.** `episodic/`, `semantic/`, `procedural/`, `ideas/` and `inbox/` contain only `.gitkeep`. `entities/registry.md` keeps only its header.
2. **Stay generic.** No project names, company names, stack-specific or vendor-specific instructions in agent files, skills or scripts. Examples are fine when clearly marked as examples and swappable; project specifics belong in a user's `PROJECT.md`.
3. **No personal information.** No names, emails, handles, internal URLs or credentials anywhere.
4. **Generated files are never hand-edited.** After changing anything under `framework/`, run `python framework/scripts/build_index.py framework/` and commit the result.
5. **Validate before committing:**
   ```
   python framework/scripts/validate.py framework/   # must print OK
   python framework/scripts/build_index.py framework/ # must leave no diff
   for f in agent-framework/scripts/*.sh; do bash -n "$f"; done
   ```
6. **Test hook scripts** against synthetic JSON (must-block exits 2, must-allow exits 0) when you change them.
7. **Bump `VERSION`** when a change affects what adopters copy: minor for additions, major for breaking changes to frontmatter, hook wiring or the memory schema.
8. **Keep files short.** Put detail in skills or docs that load on demand, not in always-loaded instruction files.
9. **Do not skip or disable tests.**

## Scope of contributions

Changes should fix or improve the framework's philosophy: durable file-based memory, generic roles, separated duties, generated files never hand-edited. Proposals that diverge from it belong in a fork. See [`CONTRIBUTING.md`](CONTRIBUTING.md).
