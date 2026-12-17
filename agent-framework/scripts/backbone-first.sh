#!/bin/bash
# Advisory hook, two modes, wired in .claude/settings.json:
#   backbone-first.sh pre   PreToolUse, matcher "Grep|Glob|Bash": when a session (or subagent) searches the code
#                           with Grep, Glob, grep, rg, find or git grep before it has read the backbone map, adds a
#                           reminder to the model's context ("start at docs/backbone/README.md, then Read the file").
#   backbone-first.sh post  PostToolUse, matcher "Read": records that the agent has read docs/backbone/ or the
#                           code index (.claude/project/code-index.md), which silences the reminder for that agent.
# Keyed by agent_id when the hook input has one (a subagent), else session_id, so a subagent that never opened the
# map is reminded even when its parent did. Reminds at most 3 times per agent: a nag that never ends is noise.
# Never blocks: always exits 0. Needs jq; without it the hook does nothing. Marker files live in
# $CLAUDE_PROJECT_DIR/.claude/tmp/ (gitignore it).
set -u
MODE="${1:-pre}"
command -v jq >/dev/null 2>&1 || exit 0
INPUT=$(cat)
TOOL=$(printf '%s' "$INPUT" | jq -r '.tool_name // empty' 2>/dev/null)
KEY=$(printf '%s' "$INPUT" | jq -r '(.agent_id // .session_id // "none")' 2>/dev/null | tr -c 'A-Za-z0-9_-' '_')
DIR="${CLAUDE_PROJECT_DIR:-.}/.claude/tmp"
READ_MARK="$DIR/backbone-read-$KEY"
COUNT_MARK="$DIR/backbone-nudges-$KEY"

if [ "$MODE" = "post" ]; then
  [ "$TOOL" = "Read" ] || exit 0
  P=$(printf '%s' "$INPUT" | jq -r '.tool_input.file_path // empty' 2>/dev/null | tr '\\' '/')
  case "$P" in
    */docs/backbone/*|docs/backbone/*|*/.claude/project/code-index.md|.claude/project/code-index.md)
      mkdir -p "$DIR" 2>/dev/null && : > "$READ_MARK" ;;
  esac
  exit 0
fi

[ -e "$READ_MARK" ] && exit 0
# What is being searched: the Grep/Glob path and pattern, or the Bash command text.
TARGET=$(printf '%s' "$INPUT" | jq -r '[.tool_input.path // "", .tool_input.pattern // "", .tool_input.command // ""] | join(" ")' 2>/dev/null | tr '\\' '/')
case "$TOOL" in
  Grep|Glob) ;;
  Bash) printf '%s' "$TARGET" | grep -Eq '(^|[|;&(]|[[:space:]])(git[[:space:]]+grep|grep|egrep|rg|find)[[:space:]]' || exit 0 ;;
  *) exit 0 ;;
esac
# Searches of the map, the memory store, run output or plain docs are not code searches.
case "$TARGET" in
  *docs/backbone*|*.claude/memory*|*shared-memory*|*/runs/*|*docs/specs*|*.claude/project*) exit 0 ;;
esac
N=$(cat "$COUNT_MARK" 2>/dev/null || echo 0)
[ "$N" -ge 3 ] && exit 0
mkdir -p "$DIR" 2>/dev/null && printf '%s' $((N + 1)) > "$COUNT_MARK"
MSG="Before searching the code: read docs/backbone/README.md, then the group file (docs/backbone/production/<group>.md) for the area, and .claude/project/code-index.md if the project has one. They name the file and its classes and members, so you can Read it directly. Search only for what the map does not answer (a string inside a file you already located, a data value). If the map has no entry for what you need, say so in your report."
jq -n --arg m "$MSG" '{hookSpecificOutput: {hookEventName: "PreToolUse", additionalContext: $m}}'
exit 0
