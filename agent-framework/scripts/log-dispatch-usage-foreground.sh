#!/bin/bash
# PostToolUse hook (matcher: "Task|Agent") -- captures REAL, non-null usage data
# for a completed FOREGROUND subagent dispatch (run_in_background: false),
# appending one JSON line to .claude/memory/.dispatch_usage_log.jsonl.
#
# Why this exists alongside log-dispatch-usage.sh (the SubagentStop hook):
# SubagentStop fires for every dispatch, foreground or background, but its
# payload never carries usage numbers in this environment (confirmed
# 2026-08-31, see the memory-store lessons on hook payload fields
# usage-data). Checking whether the ORCHESTRATOR's own Task tool call
# result carries usage data instead (2026-09-01) found that it does, in
# full -- input/output/cache tokens, duration, tool-use count -- but only
# for a FOREGROUND dispatch, since only then does the Task tool call
# itself not return until the subagent has actually finished. A background
# dispatch's Task tool call returns almost immediately with
# `{"isAsync":true,"status":"async_launched"}` and no usage data at all;
# the real numbers only ever reach the orchestrator later, in-context, as
# a task-notification -- confirmed (via a documentation query plus a live
# TaskCompleted-hook test that never fired) that no Claude Code hook event
# carries that data for an async completion. So this hook can only ever
# cover foreground dispatches. Background dispatches are logged
# best-effort by the orchestrator itself instead, via the sibling script
# log-background-dispatch-usage.sh, per CLAUDE.md's "Token accounting"
# section -- deliberately NOT hook-enforced, since no hook can do it here.
#
# Anchored to $CLAUDE_PROJECT_DIR for consistency with log-dispatch-usage.sh
# (this hook always fires in the orchestrator's own stable cwd, not a
# worktree, but there's no reason to special-case that).
#
# Model attribution (added 2026-09-18, verified via a live probe dispatch
# during this same change): the field is `.tool_response.resolvedModel`
# (e.g. "claude-sonnet-5"), NOT `.tool_response.model` -- there is no
# `.tool_response.model` key at all. Don't "fix" this back to `.model`
# without re-checking a live payload first.

set -u

MEMORY_ROOT="${MEMORY_ROOT:-${CLAUDE_PROJECT_DIR:-.}/.claude/memory}"
LOG_PATH="$MEMORY_ROOT/.dispatch_usage_log.jsonl"

INPUT=$(cat)

# Only a completed foreground dispatch has usage data. An async launch
# ({"status":"async_launched"}) or anything else is a silent no-op --
# there is nothing to log yet for it.
STATUS=$(echo "$INPUT" | jq -r '.tool_response.status // empty' 2>/dev/null)
if [ "$STATUS" != "completed" ]; then
  exit 0
fi

mkdir -p "$MEMORY_ROOT" 2>/dev/null

TS=$(date -u +%FT%TZ)

LOG_LINE=$(echo "$INPUT" | jq -c --arg ts "$TS" '
  {
    ts: $ts,
    source: "posttooluse_foreground",
    agent_id: (.tool_response.agentId // "unknown"),
    role: (.tool_response.agentType // "unknown"),
    model: (.tool_response.resolvedModel // "unknown"),
    duration_ms: (.tool_response.totalDurationMs // null),
    total_tokens: (.tool_response.totalTokens // null),
    tool_use_count: (.tool_response.totalToolUseCount // null),
    usage: {
      input_tokens: (.tool_response.usage.input_tokens // null),
      output_tokens: (.tool_response.usage.output_tokens // null),
      cache_creation_input_tokens: (.tool_response.usage.cache_creation_input_tokens // null),
      cache_read_input_tokens: (.tool_response.usage.cache_read_input_tokens // null)
    }
  }
' 2>/dev/null)

if [ -n "$LOG_LINE" ]; then
  echo "$LOG_LINE" >> "$LOG_PATH" 2>/dev/null
fi

exit 0
