#!/bin/bash
# PreToolUse hook (matcher: "Task|Agent", wired in .claude/settings.json):
# blocks a reviewer dispatch whose prompt tells the reviewer where it sits
# in the review loop or what verdict is expected before it has looked at
# anything.
#
# Real incident this closes: an orchestrator worded a reviewer dispatch as
# "likely the final round" / "intended to be the closing round" -- priming
# a fresh-context, judgment-heavy subagent's expectations before it read
# the diff. Caught only by direct user correction, not by anything
# structural. This hook is the structural version: a mechanical, best-
# effort scan for the phrase shapes that did it last time, not a claim
# that it catches every way a dispatch could bias a reviewer.
#
# Scope: only applies when dispatching the `reviewer` subagent -- other
# roles legitimately need round/status context (e.g. "this is round 2,
# here's what changed since round 1" is exactly what the dispatch template
# asks for from test-writer/implementer). If the payload doesn't identify
# which subagent is being dispatched, this fails safe by checking anyway --
# a false positive here just means rewording a dispatch prompt, which is
# cheap; a missed one means the same bias mistake shipping again.
#
# Field names (tool_input.subagent_type / tool_input.prompt) are the
# Agent tool's own documented parameter names in this environment as of
# writing -- verified empirically against a live dispatch, not guessed.

INPUT=$(cat)
SUBAGENT_TYPE=$(echo "$INPUT" | jq -r '.tool_input.subagent_type // empty' | tr '[:upper:]' '[:lower:]')
PROMPT=$(echo "$INPUT" | jq -r '.tool_input.prompt // empty')

if [ -n "$SUBAGENT_TYPE" ] && [ "$SUBAGENT_TYPE" != "reviewer" ]; then
  exit 0
fi

if [ -z "$PROMPT" ]; then
  exit 0
fi

# Case-insensitive scan for outcome/loop-position priming language.
BANNED_PATTERN='(likely|probably|should be)[^.]{0,20}(final|last|closing)[^.]{0,20}(round|pass|review|check)|final round|closing round|last round|this (is|should be) (the )?(final|last|closing)|expect(ed)? (this|it) to (pass|approve|be quick)|should (pass|approve) (quickly|easily)|straightforward (approval|pass)|just needs? (a )?(quick|final) (look|check|pass|review)|quick final (pass|check|review|look)'

if echo "$PROMPT" | grep -qiE "$BANNED_PATTERN"; then
  MATCH=$(echo "$PROMPT" | grep -oiE "$BANNED_PATTERN" | head -1)
  echo "Blocked: this reviewer dispatch's prompt contains outcome/loop-position framing (\"$MATCH\") -- telling the reviewer where it sits in the review loop or what verdict to expect primes a fresh-context, judgment-heavy check before it has looked at anything. Rewrite the dispatch to state only facts (file paths, what changed since the last round, explicit focus areas) and let the reviewer reach its own verdict. See CLAUDE.md's dispatch-prompt conventions." >&2
  exit 2
fi

exit 0
