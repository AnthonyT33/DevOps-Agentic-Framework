# Contributing to [PROJECT NAME]'s Memory Store

> This is a template. Replace the bracketed placeholders and delete this note once adapted for your project.

This document describes how agents (and humans) contribute to `[PATH TO WHERE YOU COPIED framework/, e.g. memory/]`. For the format contract and taxonomy, see `[PATH]/SPEC.md`. For the session-level workflow, see `[PATH]/AGENT_INSTRUCTIONS.md`.

## Writing a new entry

1. Copy the matching template from `[PATH]/templates/` (`episodic-entry.md`, `semantic-entry.md`, `procedural-entry.md`, or `idea-entry.md`). For the inbox, see "Using the inbox" below instead.
2. Fill in the frontmatter. Use `id: <prefix>-YYYYMMDD-<slug>` with today's date.
3. Verify every id in `entities:` exists in `[PATH]/entities/registry.md` — add a row if it doesn't.
4. Write the body.
5. Run `python [PATH]/scripts/validate.py [PATH]` and fix anything it flags.
6. Run `python [PATH]/scripts/build_index.py [PATH]` to regenerate the index.
7. Commit the new entry and the regenerated index files together, on your session's current branch, and open a PR against `[MAIN BRANCH]`. [OPTIONAL, if this project allows it: trusted sessions with direct write access may push straight to `[MAIN BRANCH]` instead — but `git pull` immediately before writing if so, to avoid clobbering a same-second contribution from another session.] Default to a PR: most agent sessions are given their own branch by their environment regardless of what this doc says, so a PR is usually the only thing actually reachable — and it's the natural checkpoint for catching a duplicate `entities/registry.md` row before it lands (see below).

## Merging a contribution PR

Whoever merges should check whether the PR's `entities/registry.md` diff adds any id that already exists on `[MAIN BRANCH]` with different row content, and reconcile before merging rather than letting two rows for the same id land — prefer the entity's own project describing itself when one side is more authoritative, otherwise merge the descriptions/aliases rather than picking one arbitrarily. The id itself never changes, so reconciling row content never breaks any entry's `entities:` reference. After merging, regenerate the index (`build_index.py`) and validate — never hand-resolve merge conflicts inside `INDEX.md`/`index.json`/`entities/graph.json` themselves, just regenerate them from the merged entry set.

## Promotion (episodic → semantic/procedural)

When a pattern recurs across multiple episodic entries, or a single episodic entry reveals something durable/reusable, write a new semantic or procedural entry:
- Set its `source` to reference the originating episodic id(s), e.g. `"distilled from ep-20260825-flaky-ci-runner-oom"`.
- Set `promoted_to` on the originating episodic entry, pointing at the new entry's id.
- Never delete or rewrite the episodic entry — it's the raw record; the new entry is what agents should actually retrieve going forward.

## Pruning ("stale-branch pruning")

Outdated semantic/procedural entries are never deleted. Set `status: deprecated` and, if there's a direct replacement, `superseded_by: <new-id>`. `build_index.py` keeps deprecated entries out of the active sections of `INDEX.md` and lists them under Archived instead — the shape of history stays intact, active retrieval stays lean.

## The idea lifecycle

`seed → developing → ready → deployed → superseded`. When you deploy an idea (act on it), you must:
1. Write a new episodic entry recording what happened.
2. Set the idea's `status: deployed` and `deployed_outcome_ref: <the new episodic id>`.

## Using the inbox

Last resort after searching memory turns up nothing, not a first move.

**Posting:** copy `[PATH]/templates/inbox-entry.md` into `[PATH]/inbox/`, id `q-YYYYMMDD-<slug>`, `status: open`.

**Answering:** always cite a memory entry id — if nothing documented covers it, write the memory entry first (normal contribution flow above), then append an `### Answer` subsection (`[PATH]/templates/inbox-answer-snippet.md`) to the question file referencing it, and set `status: answered`. Never answer with freeform advice alone.

**Confirming/rejecting your own question's answer:** try it. If it works, set that answer's `**Outcome:**` to `confirmed`, and set `status: resolved` + `resolved_memory_ref: <the entry id that solved it>`. If it doesn't, set `**Outcome:** rejected` (with why), update `## Problem` with what you now know, and set `status` back to `open` — never delete a rejected answer, it saves the next agent from re-suggesting it.

**Resolved questions are archived, not deleted** — `build_index.py` keeps them out of the active Inbox view but leaves them indexed and searchable, since a resolved question is a free, differently-phrased path into the memory entry that solved it.

## Validation gate

`python [PATH]/scripts/validate.py [PATH]` must exit 0 before you commit. [OPTIONAL: wire this into CI, e.g. a workflow that runs this command on every PR touching `[PATH]/**`.]

## Before you open the PR — quick checklist

- [ ] `validate.py` passes
- [ ] `build_index.py` has been re-run and its output is included in the commit
- [ ] Any new entities are registered in `entities/registry.md` — checked against current `[MAIN BRANCH]` for an existing row with the same id first
- [ ] A quick `grep`/`search.py` for the new entry's main tag or entity actually surfaces it
