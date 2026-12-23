# agent-framework — multi-agent red/green TDD workflow

Portable agent roles, hook scripts, skills and templates for a spec → red tests → green code → adversarial review loop. It sits on top of the memory system in [`../framework/`](../framework/); bootstrap both together.

The files are written for Claude Code's file layout (`.claude/agents/`, `.claude/settings.json` hooks). The ideas are tool-agnostic: if your tool has no equivalent of subagents or hooks, keep the role prompts and conventions and enforce the guardrails by instruction or CI. See the root `AGENTS.md` for how to adapt.

## What's here

| Path | Purpose |
|---|---|
| `agents/architect.md` | Turns a backlog item into a GIVEN/WHEN/THEN spec. Judgment and spec-writing only. |
| `agents/test-writer.md` | Writes meaningful failing tests from the spec, before any implementation. |
| `agents/implementer.md` | Writes the minimum code to make the tests pass. Cannot edit test files (hook-enforced). |
| `agents/reviewer.md` | Adversarial review in a fresh context: sees spec, tests and diff, never the implementer's reasoning. Critiques, does not fix. |
| `agents/optional/*.md.template` | Eight roles outside the TDD loop: `qa`, `ui-designer`, `analytics`, `marketing`, `administrative-assistant`, `accountant`, `db-admin`, `comms`. Fill placeholders before use. |
| `skills/dev-workflow-loop/` | The orchestrator's loop, model escalation, and usage accounting. `SKILL.md` is the short operating text; `reference.md` holds the rationale (dispatch-splitting, token accounting, "Why this shape", pin rules) and is read on demand. |
| `skills/memory-system/` | Project-local vs shared memory: what each holds, the pre-flight search routine, who writes. |
| `skills/right-sizing-files/` | When a growing file should actually be split. |
| `skills/slice-cleanup/` | End-of-slice cleanup (deletes every worktree whose work is all on the base, squash merges included) and hand-off, with a push notification when the next-session prompt is ready. |
| `scripts/` | Hook scripts and orchestrator helpers (see the table below). |
| `commands/stats.md.template` | A `/stats` slash command for loop progress and token usage. |
| `templates/` | `PROJECT.md` skeleton, orchestrator `CLAUDE.md` snippets, PR template. |
| `../VERSION` | One semver covering `agent-framework/` and `framework/` together. |

### Scripts

| Script | Kind | Role |
|---|---|---|
| `block-test-file-edits.sh` | PreToolUse hook (`Edit\|Write\|Bash`) | Blocks the implementer from editing test files. |
| `block-subagent-push.sh` | PreToolUse hook (`Bash`) | Blocks implementer/test-writer from pushing to the shared branch. |
| `restrict-architect-writes.sh` | PreToolUse hook (`Write\|Edit`) | Confines architect writes to markdown under `docs/specs/`. |
| `check-dispatch-neutrality.sh` | PreToolUse hook (`Task\|Agent`) | Blocks reviewer prompts that prime the expected verdict. |
| `check-agent-framework-version.sh` | PreToolUse hook (`Task\|Agent`) | Advisory version-drift note before dispatches; compares against the clone's `origin/main` as last fetched, not its checked-out branch. |
| `ensure-shared-memory.sh` | SessionStart hook | Clones the shared memory store if missing, and fetches `origin/main` for the version-drift note. Set `SHARED_MEMORY_URL` and optionally `SHARED_MEMORY_DIR`. |
| `session-start-digest.sh` | SessionStart hook | Prints a short must-know digest from memory. |
| `log-dispatch-usage.sh` | SubagentStop hook | Logs role and timing per dispatch. |
| `log-dispatch-usage-foreground.sh` | PostToolUse hook (`Task\|Agent`) | Captures real token usage for foreground dispatches. |
| `nudge-memory-write.sh` | Stop hook | One nudge if code changed but memory didn't. |
| `guard-external-comms.sh` | Optional PreToolUse hook | Only the `comms` role may send or publish outside the project. |
| `backbone_map.py`, `backbone_lex.py`, `backbone_python.py`, `backbone_sql.py` | Generator (not a hook) | Builds the required codebase map in `docs/backbone/` (file sizes, split flags, test:production ratio per group). An optional `sql` extractor (`".sql": "sql"` in the config's `extensions`) lists the objects each migration creates, alters or drops. Deterministic, stdlib-only. `--check` exits 0 current, 1 stale, 2 usage; run it in the test runner and CI. `test_backbone_map.py` is its test suite. Gotchas: it needs `git` wherever it runs (a sandbox image without git fails with "cannot run git"), and it maps every tracked file under a root, not only the listed extensions (unlisted ones count as `lines`), so exclude a root that mixes code with data outputs. |
| `backbone-first.sh` | Optional advisory hook (`PreToolUse` `Grep\|Glob\|Bash` as `pre`, `PostToolUse` `Read` as `post`) | Reminds an agent that searches the code (Grep, Glob, `grep`, `rg`, `find`) before it has read the backbone map: start at `docs/backbone/README.md`, then the group file, then `.claude/project/code-index.md`, and `Read` the file. Keyed by agent id (subagent) or session id; at most 3 reminders per agent; never blocks. Needs `jq`. Gitignore `.claude/tmp/`. Pair it with `templates/code-index.md.template`, a hand-kept topic-to-file table copied to `.claude/project/code-index.md`. |
| `journey_map.py`, `journey_render.py`, `test_journey_map.py` | Generator (not a hook), optional | Generates a user-journey map under `docs/journeys/` for projects with screens: a `README.md` index with three warn-only findings (no inbound navigation, target matches no route, backend call no route reaches) and `areas/<area>.md` pages listing each screen's inbound and outbound navigation and backend calls. The core is stack-agnostic; a stack extractor `journey_<name>.py` named by `.claude/journeys.json` reads the routes (`stack-overlays/journey-expo-router/` ships Expo Router, `stack-overlays/journey-nextjs/` ships Next.js App Router). Python 3.8+, stdlib only, deterministic. `--check` exits 0 current, 1 stale, 2 usage or input error; it never writes. Findings never change the exit code. Hand-written notes go in `docs/journeys/NOTES.md`, which the generator never touches. Known limitation: a route built by a helper function is unresolved and can show a false "no inbound navigation". Report-only in `slice-cleanup.sh` (`JOURNEY_MAP_GATE=1` makes it gate). |
| `stack-overlays/journey-nextjs/` (`journey_nextjs.py`, `journey_ts_scopes.py`, four `test_journey_*.py` files, README) | Optional Next.js App Router extractor for `journey_map.py` (`"extractor": "nextjs"`): `page.*` and `route.*` files as routes (a request handler is a route), group-keeping layouts, `<a href>`, `<form action>`, `redirect()` and configured redirect helpers, `supabase.rpc` backend calls. 77 tests; per-function import edges (importing one function contributes only what it references) and conditional targets (`cond ? "/a" : "/b"`); copy `journey_ts_scopes.py` next to `journey_nextjs.py`; its README has a suggested config and the limits (`fetch()` targets and helper-built hrefs are not read). |
| `stack-overlays/journey-unity/` (`journey_unity.py`, `test_journey_unity.py`, README) | Optional Unity (C#) extractor for `journey_map.py` (`"extractor": "unity"`): `*Panel`/`*View` classes as screens, `new XPanel(` as edges labelled with the enclosing member, configured type or field calls as backend calls. 11 tests; needs `backbone_csharp.py` (from `stack-overlays/backbone-csharp/`) copied beside it; its README has a suggested config and the limits. |
| `log-background-dispatch-usage.sh`, `sweep-subagent-usage.sh`, `orchestrator-usage.sh`, `slice-cleanup.sh`, `transcript-usage.jq` | Orchestrator helpers | Not hooks. Never wire them. |

All hook scripts are guardrails, not security boundaries. Unit-test each against synthetic JSON payloads (must-block exits 2, must-allow exits 0) before wiring it in.

## Bootstrap into a new project

1. Copy agents, scripts and the version marker:
   ```
   cp agent-framework/agents/*.md /path/to/project/.claude/agents/
   cp agent-framework/scripts/*.sh agent-framework/scripts/*.jq /path/to/project/scripts/
   chmod +x /path/to/project/scripts/*.sh
   cp VERSION /path/to/project/.claude/AGENT_FRAMEWORK_VERSION
   ```
2. Bootstrap the memory system (`cp -r framework /path/to/project/.claude/memory`) and follow [`../framework/README.md`](../framework/README.md). Run `validate.py` once; it should print `OK`.
3. Copy the four skills into `.claude/skills/`.
   Also copy the backbone map generator and its config: `cp agent-framework/scripts/backbone_*.py /path/to/project/scripts/`, `cp agent-framework/templates/backbone.json.template /path/to/project/backbone.json` (edit the group paths), and `cp framework/templates/config.json.template /path/to/project/.claude/memory/config.json` (set `start_date` to today; it turns on `require_slice_stats`). A language the generator does not parse natively can use a plugin from `stack-overlays/` (a C# one ships). Run `python3 scripts/backbone_map.py`, commit `docs/backbone/`, and wire `--check` into the test runner and CI. The map is required: `slice-cleanup` reports NOT READY without it.
4. Wire hooks in `.claude/settings.json` (not agent frontmatter: per-agent frontmatter hooks need interactive workspace trust and silently never fire in non-interactive sessions). Anchor every command to `$CLAUDE_PROJECT_DIR`, never `./scripts/...`, so it works from worktrees and subdirectories. The dispatch matcher is `Task|Agent`.
   ```json
   {
     "hooks": {
       "SessionStart": [{"hooks": [
         {"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/ensure-shared-memory.sh"},
         {"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/session-start-digest.sh"}
       ]}],
       "SubagentStop": [{"hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/log-dispatch-usage.sh"}]}],
       "PreToolUse": [
         {"matcher": "Task|Agent", "hooks": [
           {"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/check-dispatch-neutrality.sh"},
           {"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/check-agent-framework-version.sh"}
         ]},
         {"matcher": "Edit|Write|Bash", "hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/block-test-file-edits.sh"}]},
         {"matcher": "Write|Edit", "hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/restrict-architect-writes.sh"}]},
         {"matcher": "Bash", "hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/block-subagent-push.sh"}]}
       ],
       "PostToolUse": [
         {"matcher": "Task|Agent", "hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/log-dispatch-usage-foreground.sh"}]}
       ],
       "Stop": [{"hooks": [{"type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/scripts/nudge-memory-write.sh"}]}]
     }
   }
   ```
   Merge into any existing `settings.json`. Set `SHARED_MEMORY_URL` (and `SHARED_MEMORY_DIR` if not `$HOME/shared-memory`) for `ensure-shared-memory.sh`, or drop that hook if you have no shared store.
5. Copy `templates/PROJECT.md.template` to `.claude/PROJECT.md` and fill every placeholder. All project and stack specifics live there. The agent files stay generic; do not put project-specific instructions in them.
6. Paste `templates/CLAUDE-dev-workflow-snippet.md` into your orchestrator instructions file (`CLAUDE.md`, or `AGENTS.md` with a pointer) and fill its placeholders. Keep it short and let skills load on demand; an always-loaded file that grows past a few hundred lines gets ignored in part.
7. Copy `templates/PULL_REQUEST_TEMPLATE.md.template` to `.github/pull_request_template.md` and `commands/stats.md.template` to `.claude/commands/stats.md` (drop the `.template` suffix and header comments). If the project has dependencies, also copy `templates/dependabot.yml.template` to `.github/dependabot.yml` and keep only the ecosystems it uses.
8. Copy all of `agents/optional/` into `.claude/agents/` (drop `.template`) so the roster is available. Copying an agent wires no guard hooks and grants no tools; that stays a deliberate step (see Separation of duties).
9. Run the loop once on a small real backlog item before trusting it: spec, red, green, review, memory update.

## Separation of duties (optional)

The pattern: an agent whose job is "make tests green" must not also be the one who applies changes to real shared systems. Splitting authority removes the incentive and the blast radius.

- `db-admin` is the only role allowed to change a hosted database. Fill its `[DB VENDOR/ENGINE]`, `[DB MCP/CLI TOOLS]`, `[DB AUTHORITY SKILL]` and `[GUARD HOOK PATH]` slots, and write a `PreToolUse` guard for your vendor's tool names (allowlist-based: unknown tool means blocked).
- `comms` is the only role allowed to send or publish externally; `guard-external-comms.sh` is a worked example of the guard. Adapt its tool-name matcher to your providers.
- The implementer prepares changes (migration files, IaC); the orchestrator or the dedicated role applies them.

## Adapting to your stack

The core agents are stack-agnostic. Put stack-specific pitfalls in an overlay file such as `stack-overlays/<your-stack>.md` (a section per role: architect, implementer, reviewer, test-writer) and bind it in `PROJECT.md`'s "Skill set" section. The agents load whatever `PROJECT.md` names, so no agent file needs editing. A stack with no overlay works fine; the loop does not depend on one.

## Versioning

`../VERSION` is one semver for `agent-framework/` and `framework/` together. Projects record the version they copied in `.claude/AGENT_FRAMEWORK_VERSION`; the version-check scripts print a non-blocking note when the shared store has moved ahead. Breaking changes to agent frontmatter, hook wiring or the memory schema bump the minor or major version.
