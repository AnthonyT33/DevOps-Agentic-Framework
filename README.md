# DevOps Agentic Framework

A tool-agnostic pattern for giving AI coding agents two things: a **persistent, searchable memory** and a **disciplined multi-agent workflow** (spec → failing tests → minimal code → adversarial review).

Everything is plain markdown, JSON schemas and small Python/shell scripts. There is no service to run and no vendor lock-in. The memory half works with any agent that can read and write files. The workflow half ships with Claude Code-style agent files and hooks, and documents what to do if your tool lacks them.

This repository is a **template**. It contains no memory entries and no project-specific content.

---

## For humans

### What you get

| Part | Path | What it is |
|---|---|---|
| Memory system | [`framework/`](framework/) | A file-based long-term memory: episodic (what happened), semantic (what is true), procedural (how to), ideas, and an inbox for questions between projects. Schemas, templates, an index builder, a validator and a search script. Starts empty. |
| Agent workflow | [`agent-framework/`](agent-framework/) | Role prompts (architect, test-writer, implementer, reviewer, plus optional roles), guardrail hook scripts, skills and templates for a red/green TDD loop. |
| Version | [`VERSION`](VERSION) | One semver covering both parts. |

### Why it is shaped this way

- **Memory is files in git.** Reviewable, diffable, portable between tools and projects.
- **Retrieval has several strategies** (index, search, entity graph, inbox), because one is never enough.
- **Generated files are never hand-edited.** Scripts build the index; a validator guards the format.
- **Roles are separated.** The agent that writes code cannot edit tests; the reviewer sees only spec, tests and diff; whoever applies changes to shared systems is a different role from whoever writes code.
- **Agent files stay generic.** Everything about your project and stack goes in one `PROJECT.md`.

### Two memory stores: per project and shared

The memory system is meant to be used at two levels, both built from the same `framework/` skeleton:

| Store | Where it lives | What goes in it | Who reads and writes it |
|---|---|---|---|
| **Project memory** | Inside each project, e.g. `.claude/memory/` | Facts, decisions, procedures and history specific to that project: its architecture choices, its gotchas, what happened in each slice of work. | Agents working in that project. Committed with the project. |
| **Shared memory** | Its own git repository, created from this template | Lessons that are true across projects: a tool's quirk, a fix for a common failure, a reusable procedure, a naming or process convention. | Agents in every one of your projects. Each project clones it (the `ensure-shared-memory.sh` hook does this at session start, driven by `SHARED_MEMORY_URL`), searches it, and contributes back through branches and pull requests. |

How they work together:

1. **Search both before you act.** An agent about to debug or design something searches the project store first, then the shared store, so a lesson learned in one project is found in the next.
2. **Write where it belongs.** If a lesson only makes sense inside one project, it goes in that project's memory. If it would help any project, it goes in the shared memory. When unsure, start in the project store and promote it later.
3. **Contribute upstream.** Because the shared store is just a git repository, every project can add to it. Entries are reviewed like code, validated by the same scripts, and indexed by the same generated files.
4. **Ask across projects.** The shared store has an `inbox/` for questions one project wants another to answer. It is kept separate from your issue tracker on purpose: memory stays memory, and the backlog (features, slices, bugs) lives in issues.

This repository is the empty template for both. You create one shared-memory repository for yourself or your team, and one memory folder per project, all from `framework/`.

### Using it yourself

The fastest route is to point your agent at this repository (see "For agents" below). To do it by hand:

1. Copy `framework/` into your project (e.g. as `memory/`) and run `python scripts/validate.py .` from inside it. It should print `OK`.
2. Follow [`agent-framework/README.md`](agent-framework/README.md) to copy agents, scripts and skills and wire the hooks.
3. Fill in `PROJECT.md` from the template. That is the only place project or stack specifics belong.
4. Put a short pointer to the memory wake routine in your agent instructions file (`AGENTS.md`, `CLAUDE.md`, or your tool's equivalent).

### Tooling notes

- `AGENTS.md` is the canonical instructions file here. Other tools' files (`CLAUDE.md`, `GEMINI.md`, `.github/copilot-instructions.md`, `.cursor/rules/`) are short pointers to it, so there is one source of truth.
- Hook scripts and agent frontmatter use Claude Code's conventions. On other tools, keep the role prompts and conventions and enforce the guardrails with your tool's own mechanism or in CI.
- Hooks are guardrails, not security boundaries.

### Contributing

Contributions are welcome if they fix or improve this framework's philosophy: durable memory in plain files, generic agents, separated duties, generated files never hand-edited. If you want to diverge from that philosophy, please fork and build your own version. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

---

## For agents

You were pointed at this repository to build a similar memory and agent system in a target project. Follow these steps. Read [`AGENTS.md`](AGENTS.md) for the rules that apply while doing so.

1. **Inspect the target project.** Find its agent instructions file (`AGENTS.md`, `CLAUDE.md`, etc.), its test and build commands, and its conventions. Do not overwrite existing instructions; merge into them.
2. **Install the memory system.** Copy `framework/` into the target (default `memory/`). Do not copy anything into `episodic/`, `semantic/`, `procedural/`, `ideas/` or `inbox/`. Read `framework/README.md`, `framework/AGENT_INSTRUCTIONS.md` and `framework/SPEC.md`. Run `python <root>/scripts/validate.py <root>`; it must print `OK`.
3. **Add the wake routine to the project's instructions.** Short and by reference: read `<root>/INDEX.md` at session start, search memory before debugging, write entries as you learn, run `build_index.py` and `validate.py` before committing. Do not paste the whole spec in.
4. **Install the workflow if the project wants it.** Follow `agent-framework/README.md`:
   - If your tool supports subagent files, copy `agent-framework/agents/*.md` and the optional roles you need.
   - If it supports hooks, wire the scripts as documented there. Test each against synthetic input before relying on it.
   - If it supports neither, keep the role prompts as instructions and enforce the rules by convention or CI.
5. **Create `PROJECT.md` from the template** and fill every placeholder from what you learned in step 1. Ask the human for anything you cannot determine. Never invent project facts.
6. **Verify.** Run the validator, build the index and confirm there is no diff, run `bash -n` on every installed script, and do one small task through the loop.
7. **Report** what you installed, what you adapted, and what you could not enforce on this tool.

Hard rules:

- Never commit memory entries into this template repository.
- Never put project names, stack specifics or personal data into the generic agent files. They belong in the target's `PROJECT.md`.
- Never hand-edit `INDEX.md`, `index.json` or `graph.json`. Run the scripts.
- Never skip or disable tests to get a green result.

---

## License

Apache License 2.0. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). Copyright 2026 AnthonyT33.
