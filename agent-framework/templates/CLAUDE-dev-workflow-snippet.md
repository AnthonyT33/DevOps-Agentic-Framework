<!--
Fill-in template. Copy everything below the next line into the new project's
CLAUDE.md (a "## Dev workflow" section), then resolve every [PLACEHOLDER].
CLAUDE.md loads into every session, so this file is deliberately short: the
mechanics live in the skills copied by agent-framework/README.md bootstrap step 3
(dev-workflow-loop, memory-system, right-sizing-files, slice-cleanup). Do not
paste loop or memory prose back in here; if it is more than a paragraph, it
belongs in a skill. Stack-specific content goes in .claude/PROJECT.md and in
overlays under agent-framework/stack-overlays/, never in this file.
-->

## Dev workflow (red/green TDD, multi-agent)

The subagents in `.claude/agents/` (architect, test-writer, implementer,
reviewer) come from `agent-framework/` in `[SHARED-MEMORY REPO URL]` and are
project-agnostic. Everything specific to this product lives in
`.claude/PROJECT.md`, which each agent reads first. Put new instructions about
agent *behavior* in the agent files, and anything *product-specific* in
`PROJECT.md`.

- **Behavior change:** load the **dev-workflow-loop** skill before dispatching
  any subagent or routing a review verdict. It holds the six-step loop, model
  escalation, scope discipline and dispatch rules.
- **Pure file split, no behavior change:** skip the loop; use
  **right-sizing-files** and `PROJECT.md`'s File-size entry.
- **Memory:** the **memory-system** skill covers `.claude/memory/` (local) and
  your shared-memory repo (shared; `[SHARED-MEMORY URL / LOCAL PATH]`).
- **Hard constraints:** only the four named subagents may be spawned
  (`tools: Agent(architect, test-writer, implementer, reviewer), Read, Bash`);
  only `test-writer` edits test files (hook-enforced against `implementer`,
  instruction-only for the orchestrator). You are the strict PM: state scope
  narrowly on every architect dispatch and verify any further slice split.
- **Codebase map:** `docs/backbone/` is generated, never hand-edited. Run
  `python3 scripts/backbone_map.py` before the unfiltered test run and commit
  the output; resolve a merge conflict there only by regenerating. CI runs
  `--check` and never commits. `testing/` files are test files, `production/`
  files are the implementer's. Start every code lookup at
  `docs/backbone/README.md`, then the group file, then
  `.claude/project/code-index.md`; search (Grep, Glob, `rg`, `find`) only for
  what the map does not answer. If the project keeps a journey map
  (`docs/journeys/`), it is generated the same way and report-only by default.

### External-system write authority

The `implementer` may prepare a change to a real hosted or shared system
(database schema, infra apply, deploy, third-party config) but never applies
it. The orchestrator reviews and applies it, then re-dispatches. Describe this
project's systems here, or delete the section if there are none:

- What `implementer` prepares but must not apply: `[e.g. migration files]`
- What the orchestrator applies, and how: `[tools]`
- Any current loosening and when it ends: `[e.g. pre-launch, no real data]`

If your stack has its own write-authority mechanics (a migration tool, an IaC apply), write a stack overlay under `agent-framework/stack-overlays/<your-stack>.md` with the pitfalls specific to it.

## Git workflow (PRs)

- Base branch is `[BASE BRANCH, e.g. main]`. One PR per coherent chunk of work,
  not per session or per commit. Every completed slice ends in a PR unless the
  owner says otherwise; do not ask.
- Open the PR as soon as the slice is done. Send the owner a `PushNotification`
  (one line: PR number, what it delivers, verification status), then
  `subscribe_pr_activity`; unsubscribe once it is merged or closed. A second
  notification goes out when `slice-cleanup` is done and the next-session
  prompt is ready. Notify otherwise only for a legitimate question: once given
  a slice prompt, run it to the end.
- A PR in the shared-memory repo is reviewed and merged by a separate hourly
  agent: subscribe to it for its feedback, never merge it yourself.
- Scheduled follow-ups (`send_later`, scheduled tasks) fire into the current
  session; the owner starts new sessions.
- If the session's branch already has an open PR, keep pushing to it.
- Every slice PR body ends with a **`## Next slice`** section: the next slice
  (chosen by the MVP rule below), its issue, and why. Update status docs in the
  same PR, written in their already-merged form.

## Where state lives (no handover file)

- **Work in flight:** the issue tracker, open PRs, and `docs/specs/`. **Backlog:**
  the tracker (GitHub issues by default; substitute your own); a backlog item is an issue; a PR that finishes an issue says `Closes #N`. Off-slice ideas or
  follow-ups become a comment or a new issue (label owner actions
  `owner-action`).
- **Decisions that bind future specs:** `.claude/PROJECT.md`. **Gotchas and
  learned facts:** the memory store, searched by the task's own terms, plus a
  curated list of about 15 must-knows in `.claude/memory/session-start.md`
  (printed by `scripts/session-start-digest.sh`).
- **No standing tracker or handover issue, and no issue number in `CLAUDE.md`.**
  Per-slice history lives in the PR body, the spec and the episodic memory entry.
- **Choose the next slice by the MVP rule:** label core feature issues
  `mvp-core` and polish or deferred hardening `post-mvp`. Recommend the next
  vertical step on the `mvp-core` feature furthest from usable. Pick a
  `post-mvp` item only if it blocks that, is a privacy, safety or consent bug,
  or the owner asks. At most one `deferred` issue per feature and one
  hardening-only slice in four.
- **Starting a session:** check the framework version first (compare the
  shared-memory clone's `origin/main:VERSION` with `.claude/AGENT_FRAMEWORK_VERSION`,
  after a `git fetch origin main`, never the clone's checked-out branch; the
  dev-workflow-loop skill has the steps). If the owner names a slice, start there; otherwise
  read the latest merged PR's `## Next slice`, then open issues (`owner-action`
  first). Search issues, PRs and branches for the same item before dispatching
  `architect`.
- **End of slice:** run the `slice-cleanup` skill, then ask the human to
  `/clear` (you cannot clear your own context). Everything the next slice
  needs must already be in the tracker, `docs/specs/` or memory.
- **Keep always-read files short.** `CLAUDE.md` and `PROJECT.md` ride along on
  every dispatch: keep `PROJECT.md` a short core plus an index of topic files
  under `.claude/project/`, referenced by plain path, not `@` import.
