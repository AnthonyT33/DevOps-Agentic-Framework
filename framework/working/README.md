# Working Memory

This directory is ephemeral, per-agent/per-session scratch space — the closest file-based analog to CoALA's "working memory" for real-time coordination between concurrently active agents.

Conventions:

- One file per active agent or session, e.g. `working/<session-or-agent-slug>.md`. Freeform content — no frontmatter contract, no schema.
- Files here are expected to be frequently overwritten or deleted once the work concludes or gets promoted into a durable entry (episodic/semantic/procedural/idea).
- `scripts/build_index.py` does **not** index this directory — nothing here shows up in `INDEX.md` or `index.json`. If something here turns out to be worth keeping, write it as a proper entry in the appropriate directory instead of leaving it here indefinitely.
- Do not treat this as a place to "remember" anything long-term. If you're tempted to keep a working-memory file around past the end of your session, that's a signal it should be a real entry instead.
