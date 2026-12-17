<!--
This is a fill-in-the-blanks template, not a finished CLAUDE.md section.
Copy everything below the next line into the new project's CLAUDE.md
(as a new "## Dev workflow" section, or merged into an existing one), then
resolve every [PLACEHOLDER] and read the "ADAPT THIS EXAMPLE" call-out
before trusting it. See agent-framework/README.md's "Adapting to a
different stack" section for how stack-specific content is kept out of the
core agent files (it lives in optional overlays under
agent-framework/stack-overlays/, bound via PROJECT.md's "Skill set") — this
template mirrors that split.

This template is deliberately short: the loop mechanics, memory-system
read/write mechanics, model notes, token accounting, dispatch conventions,
and "why this shape" all live in agent-framework/skills/ instead of being
pasted inline here — copy those into the new project's `.claude/skills/`
(see README.md's "How to bootstrap" step 2.5) and reference them by name.
An earlier version of this template pasted all of that content directly
into CLAUDE.md; one adopting project found this made CLAUDE.md (which
loads unconditionally into every session) balloon past 800 lines, while
skills load on demand only when actually needed. Keep this file's own
prose short for the same reason — if you're tempted to paste more than a
paragraph of mechanics back in here, it probably belongs in a skill
instead.
-->

## Dev workflow (red/green TDD, multi-agent)

The four subagents in `.claude/agents/` (architect, test-writer,
implementer, reviewer) come from `agent-framework/` in
the shared-memory repo (`[SHARED-MEMORY REPO URL]`)
and are written to be project-agnostic — everything specific to this
product lives in `.claude/PROJECT.md` instead, which each agent reads
before doing anything. Keep new instructions for the agents' *behavior*
in the agent files themselves; keep anything *specific to this product*
in `PROJECT.md` instead, so this separation doesn't erode over time.

For any backlog item that changes behavior, use the **dev-workflow-loop**
skill — it covers the four subagents, the six-step spec → red → green →
review loop, model escalation rules, token/dispatch accounting, and the
structural reasoning behind the isolation/hook setup ("Why this shape").
Load it before dispatching any of the four subagents or routing a review
verdict.

A pure structural file split with no behavior change does **not** go
through that loop — see the **right-sizing-files** skill and
`.claude/PROJECT.md`'s File-size entry (see `PROJECT.md.template`'s
Standing non-functional constraints section) for the lightweight process
that applies instead.

The codebase map in `docs/backbone/` is generated, never hand-edited: run
`python3 scripts/backbone_map.py` before the unfiltered test run and commit the
output; resolve a merge conflict there only by regenerating. `testing/` files are
test files (only `test-writer` edits them), `production/` files are the
implementer's, and the directory itself belongs to the generator. CI runs
`--check` and never commits. `architect` reads `docs/backbone/README.md` first.

If the project has a user-facing flow of screens, it can also keep a generated
journey map (`docs/journeys/`, optional but recommended): run
`python3 scripts/journey_map.py` next to the backbone map and commit the output;
`python3 scripts/journey_map.py --check` runs alongside `backbone_map.py --check`
(CI, the test runner, `slice-cleanup.sh`). It is report-only by default: a stale
map or a finding (no inbound navigation, target matches no route, backend call
no route reaches) is raised in review, and does not block `slice-cleanup.sh`
unless the project opts in with `JOURNEY_MAP_GATE=1`. Findings are mechanical
(a helper-built route reads as unresolved), so a human or `reviewer` judges
them. `architect`, `reviewer`, `qa` and `ui-designer` use it as their agent
files describe.

See the **memory-system** skill for this project's local memory store
(`.claude/memory/`) and the cross-project shared memory repo
(your shared-memory repo; URL/path above) — what each holds, the pre-flight search routine
every subagent follows, and who writes what, when.

The orchestrator's own job in this loop is strict PM, not just dispatcher — see the dev-workflow-loop skill's "Scope discipline: hold the line on slice depth" section for the concrete rules (state scope narrowly on every architect dispatch, treat a further `## Remaining Slices` decomposition as a claim to verify rather than accept by default, track cumulative slice depth, hold any project-specific hardening-deferral rule to an every-round standard). This exists because unchecked slice-depth creep is a real, observed failure mode, not a hypothetical one.

Two hard constraints on the loop — see the dev-workflow-loop skill's "Hard
constraints" and "Why this shape" sections for the full detail: which
subagents may be spawned is a fixed set (`tools: Agent(architect,
test-writer, implementer, reviewer), Read, Bash`), and only `test-writer`
edits test files. The test-file rule is hook-enforced against the
`implementer` (`scripts/block-test-file-edits.sh`) and held for the other
roles by their tools allowlists (no Edit/Write) and instruction; the
orchestrator is bound by instruction only.

### External-system write authority (same authority split, applied beyond code)

<!-- ADAPT THIS EXAMPLE: the pattern below (implementer prepares, orchestrator
applies) generalizes to any real hosted/shared system a change needs to reach
beyond the local repo — a database schema, an infra-as-code apply, a deploy,
a third-party config change. OPTIONAL OVERLAY: if your stack has its own write-authority mechanics (a
migration tool, an IaC apply), write a stack overlay under
`agent-framework/stack-overlays/<your-stack>.md` with the agent pitfalls
specific to it.
Otherwise, describe this
project's own equivalent surface below, keeping the authority split itself:
an agent whose job is "make tests green" has every incentive to reach for
whatever unblocks it fastest, and a bad local-file change is contained
(worktree isolation, git); a bad change applied to a real shared system is
not. -->

[If this project has one or more real hosted/shared systems that changes
need to reach — a database, an infrastructure config, a third-party
service — describe here:]

- What `implementer` may prepare locally (e.g. a migration file, a config
  diff) but must never apply itself, and why (STOP and report it as ready
  for the orchestrator instead of trying to reach the real system,
  regardless of whether a tool to do so is ever added to its allowlist).
- What the **orchestrator** does instead: reviews the prepared change and
  applies it directly (using whatever tools the orchestrating session
  already has), then re-dispatches the loop to continue against the
  now-updated system. A deliberate, reviewed, one-at-a-time action — not
  something to automate into the regular red/green loop.
- Any conditions under which this is currently loosened (e.g. "pre-launch,
  no real customer data yet") and what should tighten before that
  condition no longer holds.

## Git workflow (PRs)

Open a PR regularly — don't let a session's work pile up uncommitted or sit
on a branch with no PR. A reviewer APPROVE + green suite is a natural PR
boundary: push and open the PR right after, rather than batching several
backlog items into one.

- One PR per coherent chunk of work — not one PR per session and not one
  PR per commit. **Every completed slice ends in a PR unless the owner
  explicitly says otherwise** (standing instruction; do not ask).
- Once the PR is open and ready for review, send the owner a push
  notification (`PushNotification`; one line: PR number, what it delivers,
  verification status).
- Base branch is `[BASE BRANCH, e.g. main]` unless told otherwise.
- After opening a PR, subscribe to it (`subscribe_pr_activity`) by
  default. Unsubscribe once it's merged or closed.
- If the session's designated branch already has an open PR, keep pushing
  to that branch/PR instead of opening a new one for the same chunk of
  work.
- Every slice PR body ends with a **`## Next slice`** section: the slice you
  recommend starting next (chosen by the MVP rule under "Where state lives"), the issue it belongs to, and why it is next (or
  "none can start without an owner decision: <decision>"). That section, not
  a tracker issue, is how the next session learns where to pick up.
- Update the status docs (the slice's own issue, `.claude/PROJECT.md` for a
  decision that binds specs, the memory store) **in the same PR** as the work
  they describe, written in their already-merged form. Record what the slice
  did in the PR body and its spec, never as a running narrative in an issue.

## Where state lives (no session-handover file)

Each session should map to one coherent chunk of work rather than running the
whole backlog in a single long-lived conversation. A hand-maintained
handover file goes stale in prose; keep state where it can be queried:

- **Open work and in-flight slices:** the issue tracker and open PRs (a PR body
  says what a slice finished and what is next); a spec file under
  `docs/specs/` is the durable record of a slice's intent.
- **Backlog:** the issue tracker (GitHub issues by default; substitute your own tracker). A backlog item is an issue. A PR that finishes an issue says
  `Closes #N`; an issue whose status line has gone stale is corrected in the
  PR that learned it. Issues are cheap: when something comes up that is not
  this slice's job (deferred hardening, an owner action, an idea, a follow-up
  check), add it to the related issue as a comment or open a new issue for it
  (label owner actions `owner-action`) and move on. It joins the list of things
  to do down the road.
- **Decisions:** one that binds future specs lives in `.claude/PROJECT.md`; an
  open one is a decision issue, closed with the decision stated.
- **Gotchas and learned facts:** the memory store (`.claude/memory/` and
  your shared-memory repo), found by searching for the task's own terms.
  Because an orchestrator only searches after it knows what to look for, keep
  a curated list of about 15 must-knows in `.claude/memory/session-start.md`
  (one line plus a memory entry id each) and print it at every session start
  with `scripts/session-start-digest.sh` (a `SessionStart` hook; it warns when
  an id stops resolving). Add a line only if every orchestrator needs it
  before it knows its task. Standing rules (how agent worktrees are cut, which
  command order the local database needs, git prohibitions) go here once, with
  a memory id; the end-of-slice hand-off prompt must not restate them.

**Choose the next slice by the MVP rule, not by what is nearest.** Label core
feature issues `mvp-core` and all polish and deferred hardening `post-mvp` (every
`deferred` issue is also `post-mvp`). At the end of each slice, and at session
start when the owner names no slice, list the open `mvp-core` issues with their
status lines and recommend the next vertical step (spec, database, mock,
screens, device check) on the feature furthest from usable, preferring one with
no slice yet. Pick a `post-mvp` item only if it blocks that step, is a privacy,
safety or consent bug, or the owner asks; otherwise `## Next slice` says why it
outranks a feature step. Never recommend something because it is small or has no
owner dependency. Hardening budget: at most one `deferred` issue per feature
(extend it by comment), and no more than one hardening-only slice in four.
Unchecked, every slice files its leftovers as new issues and the backlog drifts
into hardening while core features stay unspecced.

**No standing tracker or handover issue, and no issue number in `CLAUDE.md`.**
A single "tracker" issue that every slice appends to becomes the handover file
again, only harder to find and longer than anyone reads. Do not create one, and
do not name a specific issue in `CLAUDE.md`, `PROJECT.md` or a skill: issue
numbers go stale and every session would be steered to the same place. A new
session may start on any issue; it is not obliged to continue the last one.
Per-slice history lives in the PR body, the spec and the episodic memory entry;
per-feature status in that feature's own issue; owner actions, decisions and
deferred hardening each in an issue of their own.

**Starting a session.** If the owner names an issue or slice, start there.
Otherwise read the `## Next slice` section of the most recently merged PR, then
the open issues (`owner-action` first), and recommend one. Search open issues,
PRs and branches for the same item before dispatching `architect`.

**Clear the context between slices.** Every turn re-sends the whole
conversation, so a long session pays for finished work on every later turn
(in one measured session 97.7% of the orchestrator's tokens were cache reads
of its own context). When a slice is done (PR merged, or handed over with its
state written down), the orchestrator runs the `slice-cleanup` skill
(`scripts/slice-cleanup.sh`: merged worktrees, usage sweep, tracker and memory,
then a paste-ready prompt for the next session) and only then asks the human
to run `/clear` (or start a new session) before the next slice; it cannot
clear its own context. Before asking, make sure everything the next slice needs is
already in the tracker, `docs/specs/` or memory. Run
`scripts/sweep-subagent-usage.sh` first (a clear mints a new session id). Use
`/compact <what to keep>` only for a single slice that outgrows the window.

**Keep always-read files short.** `CLAUDE.md` and `.claude/PROJECT.md` ride along
on every turn of every dispatch. Keep `PROJECT.md` a short core of hard
constraints plus an index of topic files under `.claude/project/` with an
"open when / do not open when" line each; agents read the core and open only
the topic files their task touches. Use plain paths, not `@` imports (an
import loads the file every time).

## Finding code (map first, then Read; search last)

Start every code lookup at the generated backbone map: `docs/backbone/README.md`, then the group file
(`docs/backbone/production/<group>.md`, or `testing/`) for the area, then `.claude/project/code-index.md` if the project has
one. The map lists each file with its classes and members, so you usually `Read` the file directly without a search. This
applies to the orchestrator and to every subagent. Use Grep, Glob, `grep`, `rg` or `find` only for what the map does not
answer, and when the map has no entry for something, say so in your report and add a line to the code index. The
`PreToolUse` hook `scripts/backbone-first.sh` reminds an agent that searches before it has read the map; it never blocks.
