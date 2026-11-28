#!/bin/bash
# Orchestrator-invoked helper (NOT a hook -- there is no hook event that
# fires with usage data when a background/async subagent dispatch
# completes; see log-dispatch-usage-foreground.sh's own comment for why).
# Appends one JSON line to .claude/memory/.dispatch_usage_log.jsonl,
# capturing the coarse usage totals a <task-notification>'s own <usage>
# block carries for a completed background dispatch.
#
# Usage: log-background-dispatch-usage.sh <agent_id> <role> <model> <subagent_tokens> <tool_uses> <duration_ms>
#
# This is deliberately best-effort and instruction-reliant, per CLAUDE.md's
# "Token accounting" section -- the orchestrator calls this itself when a
# task-notification with a <usage> block arrives, and a missed call is an
# accepted gap, not a bug to chase. Coarser than the foreground hook's
# capture: a task-notification's <usage> block gives only a total token
# count, not the input/output/cache breakdown -- there is no richer signal
# available to the orchestrator for a background dispatch in this
# environment. `model` has no such payload to read from either -- pass
# whatever model the orchestrator dispatched this subagent with, since it
# already knows that at dispatch time.

set -u

MEMORY_ROOT="${MEMORY_ROOT:-${CLAUDE_PROJECT_DIR:-.}/.claude/memory}"
LOG_PATH="$MEMORY_ROOT/.dispatch_usage_log.jsonl"

if [ "$#" -ne 6 ]; then
  echo "Usage: $0 <agent_id> <role> <model> <subagent_tokens> <tool_uses> <duration_ms>" >&2
  exit 1
fi

AGENT_ID="$1"
ROLE="$2"
MODEL="$3"
SUBAGENT_TOKENS="$4"
TOOL_USES="$5"
DURATION_MS="$6"

mkdir -p "$MEMORY_ROOT" 2>/dev/null

TS=$(date -u +%FT%TZ)

LOG_LINE=$(jq -nc \
  --arg ts "$TS" \
  --arg agent_id "$AGENT_ID" \
  --arg role "$ROLE" \
  --arg model "$MODEL" \
  --argjson total_tokens "$SUBAGENT_TOKENS" \
  --argjson tool_use_count "$TOOL_USES" \
  --argjson duration_ms "$DURATION_MS" \
  '{
    ts: $ts,
    source: "orchestrator_notification",
    agent_id: $agent_id,
    role: $role,
    model: $model,
    duration_ms: $duration_ms,
    total_tokens: $total_tokens,
    tool_use_count: $tool_use_count,
    usage: {
      input_tokens: null,
      output_tokens: null,
      cache_creation_input_tokens: null,
      cache_read_input_tokens: null
    }
  }' 2>/dev/null)

if [ -n "$LOG_LINE" ]; then
  echo "$LOG_LINE" >> "$LOG_PATH"
fi
