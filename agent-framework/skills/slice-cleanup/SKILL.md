---
name: slice-cleanup
description: End-of-slice cleanup the orchestrator runs after a slice's PR is merged and before asking the owner to /clear. Removes every worktree whose work is all on the base branch, runs the usage sweep, brings the tracker, memory and branch up to date, then ends with a ready-to-paste prompt for the next session. Use when a PR is merged, the owner says "merge", "wrap up" or "clean up", or before asking for /clear.
---

Run this yourself, in order, as the last act of a slice. Do not ask the owner for permission for any step
marked (auto). The only thing that ends the turn is the next-session prompt in step 8, followed by the push
notification in step 9.

Project-specific values (which issue is the tracker, the base branch, the designated branch, where state lives)
come from `CLAUDE.md` ("Where state lives") and `.claude/PROJECT.md`. This skill names none of them.

1. **Confirm the merge** (auto). The slice's PR is merged (read it with the GitHub tools), you are unsubscribed from
   it, and no other open PR belongs to this slice (the script lists open PRs with dependabot's filtered out; a
   dependabot or unrelated PR is not part of the slice).
2. **Restart the branch** (auto). `git fetch origin <base> && git checkout -B <designated-branch> origin/<base>`.
   A merged PR is finished; follow-up work starts from the new base. Push it
   (`git push -u origin <designated-branch>`) so the remote branch is not behind.
3. **Worktrees** (auto). Run `scripts/slice-cleanup.sh` (dry run), read the list, then
   `scripts/slice-cleanup.sh --apply`. Standing owner rule: **a worktree whose work is all on the base is deleted,
   without asking**, wherever it is and however it got there. The script checks every linked worktree (not only
   `agent-*`), including detached ones, and removes it with its local branch when every commit is on the base
   (an ancestor; a squash merge or cherry-pick that would change nothing; or part of the head of a pull request
   merged into the base, so work superseded before the squash counts) and every uncommitted file is too.
   `node_modules` is ignored. A lock left by a process that has exited is released. Deleted directories are pruned.
   What can still remain, and what to do about each:
   - **Commits not on the base** (never pushed, or their PR not merged): land them or ask the owner to discard them.
   - **Uncommitted work not on the base:** the same. If you edited a subagent's output before committing it, the
     files differ: check them against the base, and if nothing is missing, reset the worktree
     (`git -C <wt> checkout -- . && git -C <wt> clean -fdq -e node_modules`) and re-run.
   - **Locked by a live process:** stop the finished agent, or `git worktree unlock <wt>`, and re-run.
   - **No `gh` or no network:** a squash-merged branch with later edits cannot be shown to be merged. Re-run where
     `gh` works.
   If you confirm by some other means that everything in a KEPT worktree is on the base, delete it; do not ask.
   Report to the owner only what holds work that is not on the base. Ignored files in a removed worktree (build
   output, caches, local env files) go with it.
   Subagent worktrees are where `test-writer` and `implementer` output lands, because they cannot write the
   shared checkout. When you integrate a worktree's output (apply its `git diff HEAD --binary` to the shared
   checkout, copy its untracked files, re-run the checks there, commit), reset that worktree at once with the
   command above, so this step can remove it.
4. **Usage sweep** (auto). The script runs `scripts/sweep-subagent-usage.sh --all`. Do it before `/clear`: a clear
   mints a new session id and the transcripts can no longer be found. `--all` matters even without a clear: a
   session's id can change mid-slice (a resume or restart), and a sweep keyed to the current id silently logs
   "0 new lines" for the subagents dispatched under the earlier one.
   The sweep only fills a local, gitignored log that `stats.py rollup` never reads. Persisting it is step 6.
5a. **MVP review** (auto). Before step 8, list the open `mvp-core` issues (title, status line, last slice) and
   pick the next slice by the MVP rule in `CLAUDE.md`: the next step on the `mvp-core` feature furthest from
   usable, preferring one with no slice yet. A `post-mvp` or `deferred` item qualifies only if it blocks that
   step, is a privacy, safety or consent bug, or the owner asked; otherwise state why it outranks a feature
   step. Check that the slice's new issues carry `mvp-core` or `post-mvp`, and that it filed at most one
   `deferred` issue per feature. Fix labels now.
5. **Tracker** (auto). Every issue the slice touched is true in their already-merged form: a one-line status on
   the feature issue, and anything that came up but was not the slice's job filed as a comment on the related
   issue or as a new issue (owner actions labeled `owner-action`). Do not keep, or append a slice narrative to, a
   standing tracker issue; the slice's history is in its PR body, spec and memory entry. Post the slice's applied defaults on the feature issue if you have
   not. Close issues the PR finished. If the GitHub tools cannot edit a long body, use
   `gh api -X PATCH repos/{owner}/{repo}/issues/<n> -F body=@file` (REST works where GraphQL is blocked).
6. **Memory and stats** (auto). The slice's episodic entry exists and carries its usage: the script prints the
   `stats.py dispatch-summary --since <slice_started_at>` output (the `dispatch_usage:` line) for the entry's own
   `slice_started_at`; paste it into that entry's frontmatter, with `orchestrator_usage_tokens` from
   `scripts/orchestrator-usage.sh --since <slice_started_at>` and `memory_queries_run` from `stats.py log --since`.
   If no usage was logged, add `stats_unavailable: "<reason>"` instead. The script exits NOT READY while the latest
   entry has neither. Without this step `stats.py rollup` stays empty, because it reads only what entries persist.
   Also: add a line to the session-start digest only if every
   orchestrator needs it before it knows its task. The script rebuilds and validates the index; commit any change.
   The script also runs `python3 scripts/backbone_map.py --check`; a stale or missing backbone map is a NOT READY
   item. Regenerate with `python3 scripts/backbone_map.py` and commit `docs/backbone/`. If the project has
   `scripts/journey_map.py`, the script also prints `journey_map.py --check` as a report: a stale journey map or its
   findings are for the PR or the next slice's review, not NOT READY, unless the project sets `JOURNEY_MAP_GATE=1`.
7. **Land housekeeping** (auto). Tracker edits live on the host; memory or doc changes from steps 5 and 6 go in a
   small follow-up commit on the restarted branch, pushed. Run `scripts/slice-cleanup.sh` once more and fix
   anything it flags until it prints `READY`. Do not open a PR for housekeeping alone unless the owner asks; a
   docs-only change rides with the next slice.
8. **Hand-off prompt** (last output). Tell the owner to run `/clear`, then give one fenced block they can paste as
   the first message of the next session. Keep it to about 10 lines. It must stand alone, in three parts:
   - the next slice by name, the issue it belongs to, and why it is next (the `## Next slice` section of the PR you
     just merged, checked against the `mvp-core` list from step 5a); if none can start without an owner decision, say so and give the
     decision instead,
   - only what the tracker and git cannot show: an owner answer or device check that blocks or shapes the next slice,
     or a one-off instruction for it. Do not list open owner items, deferred issues or lessons from this slice (the next
     session reads the issues), and do not repeat standing rules (they belong in `.claude/memory/session-start.md`,
     which the SessionStart hook prints; add them there once, with a memory id),
   - the first move (check the framework version as the dev-workflow-loop skill describes, read the latest merged
     PR's `## Next slice` and the open issues, then the `CLAUDE.md` session checklist, then dispatch the first agent) and one state line: base branch commit, and any KEPT worktrees or
     branches awaiting the owner. Open PRs and branches can be read from git.
   If you catch yourself pasting a rule that appeared in an earlier hand-off prompt, move it to the digest instead.
9. **Notify** (auto). Once the script prints `READY` and the prompt is written, send one `PushNotification` (under
   200 characters): cleanup is done and the next-session prompt is ready to paste after `/clear`. This is the
   second of the slice's two notifications (the first was the PR opening); send no other.

A hook cannot do this for you: hooks run shell commands on events, they cannot edit issues, judge whether a
worktree has unmerged work, or write the hand-off prompt. A `Stop` hook that flags uncommitted or unpushed work is
the useful complement.
