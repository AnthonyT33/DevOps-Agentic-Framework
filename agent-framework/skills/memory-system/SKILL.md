---
name: memory-system
description: Explains this project's local memory store (.claude/memory/) and the cross-project shared memory repo (shared-memory) -- what each holds, the pre-flight read routine, and who writes what, when. Use when a subagent needs to search either store before starting work, or when the orchestrator is deciding whether a finding belongs in project-local memory, shared memory, or both.
---

This is the orchestrator's own skill (also referenced by each of the four
dev-workflow subagents for their own pre-flight routine) -- it covers the
memory mechanics that back steps 5/6 of the dev-workflow-loop skill's TDD
loop, not the loop itself.

### Project memory (`.claude/memory/`)

This project's own architect/reviewer memory is the
shared-memory repo's (your shared-memory repo, URL/path in
`.claude/PROJECT.md` or `CLAUDE.md`) portable `framework/` — episodic/semantic/procedural/idea
entries plus a generated `INDEX.md`/`index.json`/`entities/graph.json` —
bootstrapped locally into `.claude/memory/`, not two flat accreting
markdown files. Read `.claude/memory/SPEC.md` for the taxonomy and
`.claude/memory/AGENT_INSTRUCTIONS.md` for the operational wake routine;
this section only covers how it plugs into *this* project's loop.

- **Local, not shared.** `.claude/memory/` holds only what's specific to
  this project (this product's own data-model patterns, naming conventions, and
  recurring review findings) — this is a *separate installation* of the
  same framework your shared-memory repo uses, not a client of that repo.
  Anything generalizable across projects/tools still goes to
  your shared-memory repo instead (or in addition) — see "Shared
  cross-project memory" below for that split; it's unchanged by this
  section.
- **Read (every subagent, pre-flight):** `architect`, `test-writer`,
  `implementer`, and `reviewer` each check `.claude/memory/INDEX.md`, then
  search using a distinct concrete term per facet of the task worth
  checking, not a fixed query count —
  `python3 .claude/memory/scripts/search.py .claude/memory "<term>"` per
  facet — using concrete technical terms drawn from the actual task at hand
  (function/table names, a hazard category like "tiebreak" or "timeout",
  a library/client name), not a single restatement of the task's business
  description. A generic one-shot topic query is the most common reason a
  real, relevant gotcha fails to surface — each agent file's own pre-flight
  instructions spell this out with role-specific examples. Stop once every
  nameable facet is covered, or two consecutive queries surface nothing
  new — never trust a single query alone, but a fixed count is the wrong
  target: a one-line change doesn't need as much coverage as a
  cross-cutting one, and a rote count is satisfiable by rephrasing the same
  query rather than actually covering more ground. `search.py` itself
  already bounds a bad query's blast radius — it returns a ranked top-N
  (10 by default), not the whole store, so a broad query costs precision,
  not runaway output size. This is deliberately not hook-enforced —
  unlike a `git push`, "was this search good" is a real judgment call, and
  tying a hard gate to a term count just teaches an agent to game the
  count. Instead, `python3 .claude/memory/scripts/stats.py .claude/memory
  log` reports an advisory "Query diversity" section flagging the two
  failure shapes that ARE mechanically detectable — a role that logged
  only one query, and near-duplicate queries (high word-overlap) from the
  same role — as a spot-check signal, not a requirement to satisfy. Treat a matching
  semantic/procedural entry as a checklist to write/implement/review
  against up front, and a matching `idea` entry's `trigger_conditions` as a
  prompt to confirm or refute it now rather than leaving it open
  indefinitely. When an entry actually informs the task, the agent names
  its id in its own report (or inline in a spec/review, for `architect`/
  `reviewer`'s fixed-output-format roles) — this is what lets the
  orchestrator fill in `memory_entries_used` below, distinct from an entry
  a search merely surfaced.
- **Query/hit-rate stats (mechanical, not "usefulness"):** every
  `search.py` call appends one line to a local, gitignored
  `.claude/memory/.search_log.jsonl` — never committed, and gone once the
  checkout ends. Before writing this task's episodic entry at the loop's
  step 6, run `python3 .claude/memory/scripts/stats.py .claude/memory
  log` and copy its `Queries run`/`Queries with hits` counts into that
  entry's optional `memory_queries_run`/`memory_queries_with_hits`
  frontmatter fields, and list any entry ids subagents self-reported as
  used under `memory_entries_used` (see the episodic template). This is
  how "stats over time" stays durable without committing a raw log on
  every search: the per-task counts live in each task's own
  already-durable episodic entry, and `python3 .claude/memory/scripts/
  stats.py .claude/memory rollup` sums them across every entry that has
  recorded them, giving a running cross-session total. Skip populating
  these fields entirely on a task that ran no memory searches worth
  recording — they're optional, not a mandatory checklist item that blocks
  step 6.
- **Dispatch usage rollup (real token/duration numbers, same
  local-log-to-durable-frontmatter pattern):** every real usage number this
  session captured (see the dev-workflow-loop skill's `reference.md`
  "Token accounting" section) lands in a local, gitignored
  `.claude/memory/.dispatch_usage_log.jsonl` — never committed, gone once
  the checkout ends. Before writing this task's episodic entry at step 6,
  run `python3 .claude/memory/scripts/stats.py .claude/memory
  dispatch-summary` and paste its printed `dispatch_usage: '{...}'` line
  straight into that entry's frontmatter (see the episodic template) — it's
  a JSON-encoded string, not a nested map, since this format's frontmatter
  is deliberately flat. `python3 .claude/memory/scripts/stats.py
  .claude/memory rollup` then aggregates it across every episodic entry
  that has recorded it: cumulative per-role token/duration averages, plus
  a time-ordered per-entry breakdown — the thing to actually look at after
  a workflow change (e.g. "did tests get faster to write") to see whether
  `avg_duration_ms` moved, not just a single running total that hides the
  trend. Skip populating this field entirely on a task whose dispatches
  aren't worth recording (pure diagnostic/probe work, not real task
  progress) — optional, not a mandatory checklist item.
- **Write (orchestrator-only), at the loop's step 6:** classify what's
  worth keeping into the framework's own types rather than appending prose
  to a flat file — a durable fact about the architecture/data model is
  **semantic**; a reusable spec/review convention or gotcha is
  **procedural**; a closed round/slice's outcome (what was built, what
  review found, how it resolved) is **episodic**; a still-unverified,
  not-yet-actionable pattern is an **idea** (status `seed`/`developing`,
  promoted to `deployed` with a `deployed_outcome_ref` once a later slice
  confirms it). Copy the matching template from `.claude/memory/templates/`,
  fill in `entities:` against `.claude/memory/entities/registry.md`
  (add a row first if the entity doesn't exist yet), then run `python3
  .claude/memory/scripts/build_index.py .claude/memory` and `python3
  .claude/memory/scripts/validate.py .claude/memory` before committing —
  both must pass.
- **Only the owner makes rules about their taste.** A choice made for one
  case is recorded as that case. Save it as a standing rule only when the
  owner states it as one, in their words, with what it covers.
- **Pruning is deprecation, not deletion** — this is the framework's own
  built-in hygiene, replacing the old flat-file prune-on-append/
  consolidation-pass rules this section used to specify by hand. An
  outdated semantic/procedural entry gets `status: deprecated` (and
  `superseded_by: <new-id>` if there's a direct replacement) rather than
  being rewritten or removed; `build_index.py` keeps deprecated entries
  out of `INDEX.md`'s active sections automatically, so there is no
  separate size-triggered consolidation pass to remember — the index
  regeneration IS the consolidation.

### Test-writer memory pre-flight (token/round-trip efficiency)

`test-writer` reads `.claude/memory/INDEX.md` (read-only, same as every
other subagent's pre-flight — see "Project memory" above) before drafting
scenarios, treating recurring gap patterns already on record as a
checklist to write against up front. On a round-2+ dispatch mechanically
fixing a specific, already-named reviewer finding, the orchestrator MAY
explicitly tell `test-writer` to skip the full re-read — a per-dispatch
call the orchestrator makes deliberately, never something `test-writer`
decides on its own.

### Shared cross-project memory (your shared-memory repo)

Separate from this project's own local memory store (`.claude/memory/`,
see "Project memory" above — which holds *this project's* naming
conventions and recurring findings), there is an cross-project shared memory
repo (your shared-memory repo; its URL and local path are in
`.claude/PROJECT.md` or `CLAUDE.md`) — accumulating tooling/environment/workflow knowledge across every project
that uses this same multi-agent TDD loop, not just this one. Read its own
`AGENTS.md`/`CONTRIBUTING.md`/`framework/SPEC.md` for the full contract
(entry types, entity registry, validation gate) before writing to it —
this section only covers how it plugs into *this* project's loop.

- **Local path convention:** clone (shallow) the shared-memory repo to the
  local path named in `.claude/PROJECT.md` or `CLAUDE.md` if not already
  present at session start — `git clone --depth 1 <shared-memory repo URL>
  <local path>`. (`scripts/ensure-shared-memory.sh` does this at
  `SessionStart` and honors `SHARED_MEMORY_DIR`/`SHARED_MEMORY_URL`.)
  This is an **orchestrator** action (same rationale as cloning any repo a
  session needs); subagents read it via that fixed absolute path — Read
  reaches absolute paths outside a worktree same as it does for this
  project's own files, so no per-subagent clone is needed. **The
  connector's own instructions can override the exact clone mechanics if
  they differ** (e.g. a concurrency cap on that repo's git proxy) — follow
  what the tooling tells you over what's written here if they conflict.
- **Read (every subagent, pre-flight):** `architect`, `test-writer`,
  `implementer`, and `reviewer` each check the shared-memory clone
  (path from `.claude/PROJECT.md` / `CLAUDE.md`) for entries relevant to the task at hand — same multi-query approach as
  this project's own memory (see "Project memory" above): `python3
  framework/scripts/search.py memory/ "<term>"` per targeted technical
  term, not one broad query, from that directory, or skim `memory/INDEX.md`
  — *in addition to*, not instead of, this project's own `.claude/memory/`
  pre-flight. Treat a relevant procedural/semantic entry the same way as a
  project-local memory entry: a checklist to write/implement/review against
  up front, not something to rediscover the hard way. `search.py` here logs
  to its own local `memory/.search_log.jsonl` in that clone, same mechanics
  and same "never committed, summarize with `stats.py` before writing an
  episodic entry" convention as the project-local copy.
- **Write (orchestrator-only):** for shared memory specifically, the
  trigger is the end of **each round** (the dev-workflow-loop skill's
  step 5 REQUEST CHANGES → fix → about-to-repeat-step-4 checkpoint), not
  only step 6's final APPROVE. At that checkpoint, decide per finding
  whether it's **project-specific** (a naming convention, a data-model
  pattern unique to this domain — stays in this project's own
  `.claude/memory/`, written at step 6 as before) or **generalizable
  across projects/tools** (a platform/database gotcha, a
  sandbox-environment fact, a portable orchestration pattern — belongs in
  your shared-memory repo instead, or in addition). This mirrors the
  external-system write-authority split (a database, an IaC apply, a deploy) —
  subagents read a shared resource freely, but only the orchestrator
  writes to it, so there's one consistent editor and no concurrent-write
  races against a resource other sessions also touch.
- **Write mechanics are PR-based, not a direct commit to `main`**
  (your shared-memory repo's `CONTRIBUTING.md` switched to this model —
  multiple projects/teams contribute to this same store, so a direct push
  to `main` risks silently clobbering a same-second contribution from
  another session): commit the new entry + regenerated index files on the
  clone's own current branch (a fresh session there is normally handed a
  dedicated branch by its own environment — check `git branch --show-current`
  rather than assuming `main`), push, and open a PR against `main`. Before
  merging (whether the orchestrator merges it or leaves it for a
  human/another session): `git pull` the latest `main` and check whether
  the PR's `entities/registry.md` diff adds any entity `id` that already
  exists on `main` with different row content — if so, reconcile per that
  repo's "Resolving a duplicate entity row" rules (prefer the entity's own
  project describing itself; otherwise merge the two descriptions rather
  than picking one) before merging, never let two rows for the same id
  land. After merging, regenerate the index (`build_index.py`) and
  re-validate (`validate.py`) against the merged state — a merge can leave
  `INDEX.md`/`index.json`/`entities/graph.json` stale even when the
  entries themselves merged cleanly; never hand-resolve conflicts in those
  three generated files, just regenerate them. A GitHub Actions workflow
  in your shared-memory repo (`.github/workflows/validate-memory.yml`) now
  runs `validate.py` automatically on any PR touching `memory/**` —
  `validate.py` already detects a duplicate entity id landing twice in one
  merged tree, so this converts "whoever merges should check" from a
  manual step into a CI gate, per that repo's own `CONTRIBUTING.md` naming
  this as a reasonable follow-up once the store saw enough concurrent
  contribution to warrant it. Still do the manual `git pull` + diff check
  before merging regardless — CI catches a bad merge after the fact, not
  before you've already opened it. **A separate agent reviews and merges
  PRs in the shared-memory repo every hour.** After opening a PR there,
  subscribe to it (`subscribe_pr_activity`) so that agent's comments and
  conflict notices reach you, answer them on the PR branch, and never merge
  it yourself; unsubscribe when it is merged or closed. Follow that repo's own
  `CONTRIBUTING.md`/`AGENTS.md` for the current, authoritative version of
  this workflow if it and this summary ever disagree — it's the source of
  truth, this is a pointer to it.

When an episodic entry covers a slice that needed a retarget step, record the cost in one line: tests and files broken, how many were fixed by a generator versus by hand, and the subagent tokens spent; tag it `test-pin-cost`. Two consecutive entries naming the same pin family trigger the dev-workflow-loop skill's step 3a "make it cheap" backlog item.
