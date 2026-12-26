#!/bin/bash
# Blocks the implementer from modifying test files -- via Edit/Write directly,
# and via a Bash-mediated write/delete to the same file shapes (a redirect,
# `sed -i`, `tee`, `rm`, a common scripting-language write call).
#
# The Bash half closes a documented, previously-real gap: a role with Bash in
# its tool list could edit or delete a test file without ever calling Edit or
# Write, and the old matcher-scoped-to-Edit|Write hook never saw it. See
# memory-store lessons on hook matchers for the real incidents this closes.
#
# Wiring note: this hook used to live in implementer.md's own frontmatter
# `hooks:` block, scoped to just that role by Claude Code's own per-agent
# hook mechanism. That mechanism turned out to silently never fire in this
# environment -- project-level subagent frontmatter hooks require the repo
# folder to have gone through Claude Code's interactive workspace-trust
# dialog first (added in v2.1.218; see
# https://code.claude.com/docs/en/sub-agents#hooks-in-subagent-frontmatter),
# which never happens in a non-interactive/remote session. Live-testing with
# a real dispatch confirmed a Bash-mediated test-file write executed
# uncontested despite this hook's own logic being correct in isolation. This
# hook now lives at the settings.json level instead (which fires regardless
# of trust state -- confirmed by the same live test), and does its own role
# scoping below via the `agent_type` field Claude Code adds to a PreToolUse
# payload when the tool call originates from inside a subagent dispatch
# (absent for the orchestrator's own tool calls, which is deliberate --
# CLAUDE.md's own "Never let the implementer or any subagent OTHER THAN
# test-writer edit test files directly" section already notes the
# orchestrator itself is bound by instruction only, not by this hook). See
# (see the memory-store lesson on per-agent frontmatter hooks needing workspace trust)
# workspace-trust entry.
#
# This is a heuristic, not a shell parser: it flags a write/delete indicator
# co-occurring anywhere in the command string with a path matching the
# test-file pattern, not precise source/destination parsing (a `cp real.ts
# foo.test.ts` and a `cp foo.test.ts /tmp/` are not distinguished, so both
# would be flagged -- `cp`/`mv` are deliberately NOT in the write-indicator
# set below for exactly that reason, to keep false positives on ordinary
# reads down). Treat this as a strong deterrent and an audit trigger, not an
# absolute guarantee -- verify via `git diff --stat` against the
# implementer's assigned file scope as the real backstop.

INPUT=$(cat)

AGENT_TYPE=$(echo "$INPUT" | jq -r '.agent_type // empty')
case "$AGENT_TYPE" in
  implementer|implementer-*) ;;
  *) exit 0 ;;
esac

# tests?/ and __tests__/ match at the start of a path or after any non-word
# boundary (so relative `tests/foo.ts` and absolute `/abs/tests/x` both match,
# while `src/attest/x.ts` and `contest/x.ts` do not). A bare `(^|/)` would not
# work inside the Bash write regex below, where the path is preceded by a space
# or `>` rather than a line start. The second TARGET_WRITE alternative below covers a
# redirect that is immediately followed by the directory (`>tests/x`, `>>tests/x`): the
# redirect character itself is consumed by the first alternative, so no boundary character
# is left in front of `tests/`.
TEST_FILE_PATTERN='(\.test\.|\.spec\.|(^|[^[:alnum:]_-])tests?/|(^|[^[:alnum:]_-])__tests__/)'

block() {
  echo "Blocked: the implementer may not modify test files. Escalate to the test-writer or PM if a test appears wrong." >&2
  exit 2
}

FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // empty')
# Windows tools send C:\...\tests\x.py; the pattern below only knows forward slashes.
FILE_PATH=${FILE_PATH//\\//}
if [ -n "$FILE_PATH" ] && echo "$FILE_PATH" | grep -iE "$TEST_FILE_PATTERN" > /dev/null; then
  block
fi

COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty')
if [ -n "$COMMAND" ]; then
  # Strip file-descriptor redirects that never write a file (2>&1, 2>/dev/null,
  # &>/dev/null, >/dev/null) so a read-only command that merely names a test
  # file is not blocked, then require the write indicator to point AT a test
  # file (a redirect/tee/rm/sed -i target) instead of co-occurring anywhere in
  # the command: `cat a.test.ts | grep -c "x >= 1"` and `vitest run a.test.ts
  # -t "a -> b"` are reads and must pass.
  CLEANED=$(printf '%s' "$COMMAND" | sed -E 's/[0-9]*>&[0-9-]//g; s/(&>|[0-9]*>>?)[[:space:]]*\/dev\/null//g')
  CLEANED=${CLEANED//\\//}   # also catch backslash paths inside a command
  TARGET_WRITE="(>>?[[:space:]]*[^[:space:];&|]*${TEST_FILE_PATTERN}|>>?[[:space:]]*(tests?|__tests__)/|\btee\b[^|;&]*${TEST_FILE_PATTERN}|\brm\b[^|;&]*${TEST_FILE_PATTERN}|\bsed\b[^|;&]*[[:space:]]-[a-zA-Z]*i[^|;&]*${TEST_FILE_PATTERN})"
  SCRIPT_WRITE="(writeFileSync|write_text|\.write\(|open\([^)]*[\"']w)"
  if echo "$CLEANED" | grep -qiE "$TARGET_WRITE"; then
    block
  fi
  if echo "$CLEANED" | grep -qiE "$SCRIPT_WRITE" && echo "$CLEANED" | grep -qiE "$TEST_FILE_PATTERN"; then
    block
  fi
fi

exit 0
