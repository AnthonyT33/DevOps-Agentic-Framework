#!/bin/bash
# SubagentStop hook: appends one JSON line per completed subagent dispatch
# to .claude/memory/.dispatch_log.jsonl, capturing whatever role/usage
# information is actually available.
#
# Why this exists: the token/cost story for this workflow previously
# rested entirely on a proxy (reviewer-rounds-per-slice), because nothing
# captured real usage anywhere. This is real plumbing for that gap.
#
# Honesty note (see CLAUDE.md's "Model notes"/token-logging section): the
# exact fields Claude Code's SubagentStop payload carries are not fully
# documented as of writing, and were not empirically confirmed to include
# token/cost numbers (only role/completion metadata was confirmed). This
# script does NOT assume any specific usage field exists -- it captures
# the raw payload verbatim (so nothing is lost if usage fields DO turn out
# to be present) and best-effort-extracts a handful of plausible field
# paths. Treat whatever this log accumulates as "whatever Claude Code
# actually gives us," not as a guaranteed token count -- verify what's
# really landing in it (`tail -1 .claude/memory/.dispatch_log.jsonl`)
# before relying on it for a real number in an episodic entry.
#
# Best-effort and non-blocking: a logging failure must never break a
# subagent's completion, so every step here degrades to a no-op on error.
#
# Path note (real bug, found 2026-08-31): SubagentStop fires with the
# subprocess's own cwd set to whatever the completing dispatch's cwd was --
# for a worktree-isolated role (implementer/test-writer) that's the
# dispatch's own ephemeral worktree directory
# (<repo>/.claude/worktrees/agent-<id>), not the main checkout. A relative
# MEMORY_ROOT resolved against that cwd either writes into the worktree's
# own doomed copy of .claude/memory/ (lost the moment the worktree
# auto-cleans, which can happen concurrently with or before this hook
# fires) or fails outright if the worktree is already gone. Confirmed live:
# every dispatch from a worktree-isolated role was silently missing from
# this log the entire time MEMORY_ROOT defaulted to a bare relative path.
# Fix: anchor to $CLAUDE_PROJECT_DIR, which Claude Code documents as
# exported to every hook subprocess regardless of its own cwd (see
# hooks.md's path-placeholders section) -- confirmed live to hold the main
# checkout's absolute path in both the worktree-cwd and main-cwd cases.
# MEMORY_ROOT itself is still overridable for local testing (falls back to
# the old relative behavior if CLAUDE_PROJECT_DIR is unset, e.g. when
# piping a payload into this script by hand outside a real Claude Code
# hook invocation).

set -u

MEMORY_ROOT="${MEMORY_ROOT:-${CLAUDE_PROJECT_DIR:-.}/.claude/memory}"
LOG_PATH="$MEMORY_ROOT/.dispatch_log.jsonl"

INPUT=$(cat)

mkdir -p "$MEMORY_ROOT" 2>/dev/null

TS=$(date -u +%FT%TZ)
# Confirmed live 2026-08-31: the real field is `agent_type`, not
# `subagent_type` -- the first guess was wrong and silently logged every
# real dispatch as "unknown" until caught by inspecting actual log output.
ROLE=$(echo "$INPUT" | jq -r '.agent_type // .subagent_type // .tool_input.subagent_type // empty' 2>/dev/null)
[ -z "$ROLE" ] && ROLE="unknown"

# Try a handful of plausible field paths for usage numbers; every one
# defaults to null if absent, rather than failing. Cache fields matter
# more than the raw totals for THIS workflow specifically: the dispatch
# convention is "point at artifacts by path, don't inline them" precisely
# so the same spec/diff/schema-snapshot content gets re-read across
# rounds -- cache_read vs. cache_creation is the number that would actually
# show whether that convention is paying off, not just total tokens spent.
USAGE=$(echo "$INPUT" | jq -c '{
  input_tokens: (.usage.input_tokens // .total_input_tokens // null),
  output_tokens: (.usage.output_tokens // .total_output_tokens // null),
  total_tokens: (.usage.total_tokens // .total_tokens // null),
  cache_creation_input_tokens: (.usage.cache_creation_input_tokens // null),
  cache_read_input_tokens: (.usage.cache_read_input_tokens // null)
}' 2>/dev/null)
[ -z "$USAGE" ] && USAGE='{"input_tokens":null,"output_tokens":null,"total_tokens":null,"cache_creation_input_tokens":null,"cache_read_input_tokens":null}'

RAW_ESCAPED=$(echo "$INPUT" | jq -c '.' 2>/dev/null)
[ -z "$RAW_ESCAPED" ] && RAW_ESCAPED='{}'

LOG_LINE=$(jq -nc --arg ts "$TS" --arg role "$ROLE" --argjson usage "$USAGE" --argjson raw "$RAW_ESCAPED" \
  '{ts: $ts, role: $role, usage: $usage, raw: $raw}' 2>/dev/null)

if [ -n "$LOG_LINE" ]; then
  echo "$LOG_LINE" >> "$LOG_PATH" 2>/dev/null
fi

# Real usage comes from the subagent's own transcript, which carries the full
# input/output/cache breakdown even for a background dispatch. The transcript
# is cumulative, so a resumed agent gets a fresh line on every fire; readers
# keep the latest line per agent_id.
USAGE_LOG_PATH="$MEMORY_ROOT/.dispatch_usage_log.jsonl"
TRANSCRIPT=$(echo "$INPUT" | jq -r '.agent_transcript_path // empty' 2>/dev/null)
AGENT_ID=$(echo "$INPUT" | jq -r '.agent_id // empty' 2>/dev/null)
[ -z "$AGENT_ID" ] && AGENT_ID="unknown"

if [ -n "$TRANSCRIPT" ] && [ -f "$TRANSCRIPT" ] && [ -s "$TRANSCRIPT" ]; then
  USAGE_JQ="$(dirname "${BASH_SOURCE[0]}")/transcript-usage.jq"
  USAGE_LINE=$(jq -R -s -c --arg ts "$TS" --arg role "$ROLE" --arg agent "$AGENT_ID" -f "$USAGE_JQ" "$TRANSCRIPT" 2>/dev/null)
  if [ -n "$USAGE_LINE" ]; then
    echo "$USAGE_LINE" >> "$USAGE_LOG_PATH" 2>/dev/null
  fi
fi

exit 0
