#!/bin/bash
# PreToolUse hook (matcher: "Bash") wired at the top level in
# .claude/settings.json: blocks any `git push` issued from inside an
# implementer or test-writer dispatch.
#
# Both agent files already instruct "commit locally, do not push -- the
# orchestrator integrates and pushes, serialized" (this is the fix for a
# real lost-update incident: two parallel dispatches both pushing directly
# to the shared branch, one silently reverting the other's commit with no
# merge conflict). That instruction was previously enforced by nothing --
# this hook makes the "no subagent pushes to the shared branch" rule a
# tool-level boundary instead of something a role has to remember, the
# same way block-test-file-edits.sh already does for test-file edits.
#
# Wiring note: this hook used to live in implementer.md's/test-writer.md's
# own frontmatter `hooks:` block, scoped to just that role by Claude Code's
# own per-agent hook mechanism. That mechanism turned out to silently never
# fire in this environment -- project-level subagent frontmatter hooks
# require the repo folder to have gone through Claude Code's interactive
# workspace-trust dialog first (added in v2.1.218; see
# https://code.claude.com/docs/en/sub-agents#hooks-in-subagent-frontmatter),
# which never happens in a non-interactive/remote session. Live-testing
# with a real dispatch confirmed the git push executed uncontested. This
# hook now lives at the settings.json level instead (which fires
# regardless of trust state -- confirmed by the same live test), and does
# its own role scoping below via the `agent_type` field Claude Code adds
# to a PreToolUse payload when the tool call originates from inside a
# subagent dispatch (absent for the orchestrator's own tool calls). See
# (Per-agent frontmatter hooks need workspace trust, which non-interactive
# sessions lack, so wire this in settings.json instead.)
#
# Matcher note (Bash-mediated edits and commands bypass tool-name matchers): a hook keyed
# to a specific tool name only sees calls through that tool. This hook is
# deliberately keyed to "Bash" itself -- not to a narrower pattern -- so
# there's no equivalent gap here: implementer/test-writer have no other
# tool capable of running `git`.

INPUT=$(cat)

AGENT_TYPE=$(echo "$INPUT" | jq -r '.agent_type // empty')
case "$AGENT_TYPE" in
  implementer|implementer-*|test-writer|test-writer-*) ;;
  *) exit 0 ;;
esac

COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command // empty')

# Match `git push` as a real invocation (push as the actual subcommand
# position, optionally after flag tokens like `-C <dir>`), not as a
# substring inside an unrelated command (a commit message, a `grep push`,
# an echo). Anchored on `\bgit\b` so it fires independently inside any
# `&&`/`;`/`|`-chained segment of the command, without needing to parse
# shell chaining explicitly.
if echo "$COMMAND" | grep -qE '\bgit(\s+(-[A-Za-z]+|--[A-Za-z-]+)(\s+\S+)?)*\s+push\b'; then
  echo "Blocked: this role does not push to the shared branch. Commit your work locally (in your own worktree branch) and report the commit(s) -- the orchestrator integrates and pushes them, serialized against anything else touching the branch. See the dev-workflow-loop skill's \"Why this shape\" section for why this is enforced rather than just instructed." >&2
  exit 2
fi

exit 0
