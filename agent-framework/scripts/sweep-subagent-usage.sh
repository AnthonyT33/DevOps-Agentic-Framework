#!/bin/bash
# Backfills .dispatch_usage_log.jsonl from a session's subagent transcripts
# (<projects-dir>/*/<session-id>/subagents/agent-*.jsonl), for dispatches whose
# SubagentStop hook did not fire or was missed. Idempotent: an agent gets a new
# line only when its transcript total differs from its latest logged line.
#
# Usage: sweep-subagent-usage.sh [--all | --session-id ID] [--projects-dir DIR]
# Defaults: $CLAUDE_CODE_SESSION_ID and ~/.claude/projects.
# --all sweeps every session of THIS project: the running session, its transcript folder under the projects dir, and the folders
# of sessions started in its .claude/worktrees. Never other projects', whose usage would land in this log
# and make the sweep take many minutes. Use it at slice end: a session's id can change mid-slice (a resume
# or restart), and the id in $CLAUDE_CODE_SESSION_ID then misses the subagents dispatched under the earlier
# id. Idempotent, so sweeping old sessions again is harmless.

set -u

SESSION_ID="${CLAUDE_CODE_SESSION_ID:-}"
ALL=0
PROJECTS_DIR="${HOME:-}/.claude/projects"
while [ $# -gt 0 ]; do
  case "$1" in
    --all)
      ALL=1
      shift
      ;;
    --session-id|--projects-dir)
      if [ $# -lt 2 ]; then
        echo "sweep-subagent-usage: $1 needs a value" >&2
        exit 2
      fi
      if [ "$1" = "--session-id" ]; then SESSION_ID="$2"; else PROJECTS_DIR="$2"; fi
      shift 2
      ;;
    *)
      echo "sweep-subagent-usage: unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [ "$ALL" -eq 0 ] && [ -z "$SESSION_ID" ]; then
  echo "sweep-subagent-usage: no session id (pass --all, --session-id or set CLAUDE_CODE_SESSION_ID)" >&2
  exit 1
fi

MEMORY_ROOT="${MEMORY_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.claude/memory}"
USAGE_LOG_PATH="$MEMORY_ROOT/.dispatch_usage_log.jsonl"
USAGE_JQ="$(dirname "${BASH_SOURCE[0]}")/transcript-usage.jq"

SESSION_DIRS=()
if [ "$ALL" -eq 1 ]; then
  # Claude Code names a project's transcript folder after its path, every other character turned into "-".
  # The first worktree listed is the main checkout, so this works from inside a linked worktree too.
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  ROOT=$(git -C "$SCRIPT_DIR" worktree list --porcelain 2>/dev/null | sed -n '1s/^worktree //p')
  [ -n "$ROOT" ] || ROOT=$(dirname "$SCRIPT_DIR")
  command -v cygpath >/dev/null 2>&1 && ROOT=$(cygpath -m "$ROOT")
  KEY=$(printf '%s' "$ROOT" | sed 's/[^A-Za-z0-9]/-/g')
  shopt -s nocasematch # a Windows drive letter's case varies
  for d in "$PROJECTS_DIR"/*/*/subagents; do
    [ -d "$d" ] || continue
    project=${d%/*/subagents}
    case "${project##*/}" in
      "$KEY" | "$KEY"--claude-worktrees-*) SESSION_DIRS+=("$d") ;;
      # The running session is always this project's, even when it was started in a directory above the repo.
      *) [ -n "$SESSION_ID" ] && [ "$(basename "${d%/subagents}")" = "$SESSION_ID" ] && SESSION_DIRS+=("$d") ;;
    esac
  done
  shopt -u nocasematch
else
  for d in "$PROJECTS_DIR"/*/"$SESSION_ID"/subagents; do
    [ -d "$d" ] && SESSION_DIRS+=("$d")
  done
fi
if [ ${#SESSION_DIRS[@]} -eq 0 ]; then
  [ "$ALL" -eq 1 ] && SESSION_ID=""
  echo "sweep-subagent-usage: no subagents directory for ${SESSION_ID:-this project} under $PROJECTS_DIR" >&2
  exit 1
fi

mkdir -p "$MEMORY_ROOT" 2>/dev/null
NOW=$(date -u +%FT%TZ)
SWEPT=0
NEW=0
for dir in "${SESSION_DIRS[@]}"; do
  for file in "$dir"/agent-*.jsonl; do
    [ -f "$file" ] || continue
    [ -s "$file" ] || continue
    name=$(basename "$file" .jsonl)
    agent_id="${name#agent-}"
    role=""
    meta="$dir/$name.meta.json"
    [ -f "$meta" ] && role=$(jq -r '.agentType // empty' "$meta" 2>/dev/null)
    [ -z "$role" ] && role="unknown"
    ts=$(jq -R -r 'fromjson? | .timestamp? // empty | sub("\\.[0-9]+"; "")' "$file" 2>/dev/null | tail -n 1)
    [ -z "$ts" ] && ts="$NOW"
    line=$(jq -R -s -c --arg ts "$ts" --arg role "$role" --arg agent "$agent_id" -f "$USAGE_JQ" "$file" 2>/dev/null)
    [ -z "$line" ] && continue
    SWEPT=$((SWEPT + 1))
    last_total=""
    if [ -f "$USAGE_LOG_PATH" ]; then
      last_total=$(jq -R -r --arg id "$agent_id" 'fromjson? | select(.source == "subagent_transcript" and .agent_id == $id) | .total_tokens' "$USAGE_LOG_PATH" 2>/dev/null | tail -n 1)
    fi
    new_total=$(echo "$line" | jq -r '.total_tokens')
    if [ "$last_total" != "$new_total" ]; then
      echo "$line" >> "$USAGE_LOG_PATH"
      NEW=$((NEW + 1))
    fi
  done
done

echo "$SWEPT agents swept, $NEW new lines"
