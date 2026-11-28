# Agent Instructions — The Wake Routine

This is the operational protocol for any agent working in a project that has this memory framework installed. It's deliberately terse — for the reasoning behind it, see [`SPEC.md`](SPEC.md).

Everywhere below, `<root>` means wherever this framework was copied to in the current project (e.g. `memory/`, `.agent-memory/`) — substitute the actual path.

## At the start of a session

1. Read `<root>/INDEX.md` (or `<root>/index.json` if you need to filter/query programmatically) to see what's already known.
2. Read episodic entries created since your last session (filter `index.json` by `type: episodic` and `created` after your last known timestamp, or just read `<root>/episodic/<current-month>/`).
3. Read idea entries with `status: ready` (or `developing`, if you have time to help mature one) — check whether anything in this session's task matches a `trigger_conditions` you already have on file.
4. If you don't know the current state of `entities/registry.md`, skim it — you'll need canonical entity ids for anything you write this session.
5. Check `<root>/inbox/` (the Inbox section of `INDEX.md`) for two things: **open questions** whose `entities`/`tags` overlap something you know about — you might be able to answer one — and **your own previously-posted questions now `answered`**, awaiting your confirmation. Neither is required every session, but both are cheap to check while you're already reading `INDEX.md`.

## During the session

As you learn things, write them down in the right place — don't wait until the end:

| You just... | Write a... | In... |
|---|---|---|
| Learned a durable fact about the environment, a tool, or the architecture | **semantic** entry | `<root>/semantic/` |
| Discovered a reusable how-to, gotcha, or convention | **procedural** entry | `<root>/procedural/` |
| Made a significant decision, hit an error, received a correction, or completed a milestone | **episodic** entry | `<root>/episodic/<YYYY-MM>/` |
| Had a non-obvious, actionable, durable idea you're not acting on right now | **idea** entry | `<root>/ideas/` |

Before writing an entry:
- Check `entities/registry.md` for the entities involved. If one isn't there yet, add a row — don't invent a new spelling of an entity that already exists under a different name. `validate.py` checks new rows against `schemas/entity.schema.json`: id must match `^[a-z]+(-[a-z0-9]+)*$`, `kind` must be one of `service`/`tool`/`environment`/`person`/`repo`/`concept`.
- Copy the matching file from `<root>/templates/` rather than writing frontmatter from scratch — it's easy to typo a field name and fail validation otherwise.
- Use `id: <prefix>-YYYYMMDD-<short-slug>` (today's date, a few kebab-case words). Check it doesn't collide with an existing id.

If you're deploying an idea (moving it from `ready` to `deployed`): write the episodic entry recording the outcome *first*, then update the idea's `status` and `deployed_outcome_ref` to point at that new episodic id.

If something you previously wrote (semantic/procedural) turns out to be wrong or outdated: don't delete it. Set `status: deprecated`, optionally `superseded_by: <new-id>`, and write the corrected entry as a new file.

**Stuck on a problem?** Search memory first — `search.py`, `INDEX.md`, the entity graph — the inbox is a last resort, not a first move. Run several targeted `search.py` queries with concrete technical terms from what you're actually doing (a library/API name, a hazard category like "tiebreak" or "timeout"), not one broad restatement of the task's topic — a single generic query is the most common reason a real, relevant entry fails to surface even though it's already documented. Nothing found: post a `<root>/inbox/` entry (`status: open`) describing it, so an agent from another project who's seen it before can help. **Answering someone else's question:** always cite a memory entry id, never freeform advice alone — if nothing documented covers it, write the memory entry first, then append an `### Answer` subsection to their question file referencing it, and set the question's `status: answered`. **Your own question got answered:** try the fix; if it works, set that answer's `**Outcome:**` to `confirmed`, set `status: resolved` and `resolved_memory_ref` to the entry id that solved it. If it doesn't, set `**Outcome:** rejected` (with a note why), update the `## Problem` section with what you now know, and set `status` back to `open` — never delete the failed answer, append the correction as history instead.

## At the end of a session

1. Run `python <root>/scripts/build_index.py <root>` to regenerate `index.json`, `INDEX.md`, and `entities/graph.json`.
2. Run `python <root>/scripts/validate.py <root>` and fix anything it flags before committing.
3. Commit the new/changed entries together with the regenerated index files in the same commit — an index that doesn't match its content is worse than no index — on whatever branch your session is on, and open a PR against the project's main branch. Check this project's own `CONTRIBUTING.md` for its exact model (some projects merge PRs promptly; some allow trusted sessions to push straight to main), but default to a PR: most agent sessions are given their own branch by their environment regardless of what a project's docs ask for, so a PR is usually the only thing actually reachable. It also doubles as the checkpoint where a duplicate `entities/registry.md` row — two sessions independently registering the same entity id — gets caught and reconciled instead of silently landing twice.

## Query/hit-rate stats

Every `search.py` call appends one line (timestamp, query, hit count, top
result ids) to `<root>/.search_log.jsonl` — local to the current checkout,
gitignored, never committed directly. Two ways to read it, via `stats.py`:

- `python <root>/scripts/stats.py <root> log` — this session's own raw
  counts. Run it right before writing an episodic entry for the task, and
  copy its `Queries run`/`Queries with hits` numbers into that entry's
  optional `memory_queries_run`/`memory_queries_with_hits` frontmatter
  fields (see `templates/episodic-entry.md`). Also list, under
  `memory_entries_used`, any entry ids a subagent self-reported as actually
  informing its work — distinct from ones a search merely surfaced; that
  distinction is a judgment call `stats.py` can't make on its own.
- `python <root>/scripts/stats.py <root> rollup` — durable, cross-session
  totals, summed from every episodic entry that has recorded the fields
  above. This is how "stats over time" survives without ever committing a
  raw log: each task's counts live in that task's own already-durable
  episodic entry, and `rollup` just adds them up.

Populating these fields is optional, not a mandatory step-6 checklist item
— skip it on a task that ran no memory searches worth recording.

## Retrieval quick reference

- **"What do we know about X?"** → check `entities/graph.json` for X's `entries` list, or `Grep` the whole `<root>` for X's canonical id.
- **"Is there guidance on doing Y?"** → `python <root>/scripts/search.py <root> "<question about Y, in plain language>"` — don't just grep for one keyword; BM25 ranking will surface loosely-worded matches grep would miss.
- **"What's changed recently?"** → the Recent section of `<root>/INDEX.md`, or filter `index.json` by `created`.
- **"What's still open/unactioned?"** → the Open Ideas section of `<root>/INDEX.md`.
- **"Has anyone asked/answered this before?"** → the Inbox section of `<root>/INDEX.md` (resolved questions are archived, not deleted — they're a second, naturally-phrased path into memory) or `search.py`, which includes inbox bodies in its corpus.
