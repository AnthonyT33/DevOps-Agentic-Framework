#!/bin/bash
# Prints the orchestrating session's own token usage as one JSON object, read
# from its session transcript. Subagent usage is logged separately by the
# SubagentStop hook; sidechain lines are ignored here so nothing counts twice.
#
# Usage: orchestrator-usage.sh [--since <timestamp>] [TRANSCRIPT_PATH]
#
# Without TRANSCRIPT_PATH, ~/.claude/projects/*/$CLAUDE_CODE_SESSION_ID.jsonl
# is used (the newest by mtime if several project directories hold a copy,
# which is then named on stderr). If that variable is unset, the newest *.jsonl directly under
# ~/.claude/projects/<project dir with / replaced by -> is used instead, and
# its path is printed to stderr.
# --since counts only messages at or after that instant (inclusive); it takes
# an ISO-8601 timestamp (Z, fractional seconds or +HH:MM/-HH:MM offset) or a
# bare YYYY-MM-DD read as UTC midnight.

set -u

SINCE=""
HAS_SINCE=0
TRANSCRIPT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --since)
      if [ $# -lt 2 ]; then
        echo "orchestrator-usage: --since needs a value" >&2
        exit 1
      fi
      SINCE="$2"
      HAS_SINCE=1
      shift 2
      ;;
    *)
      TRANSCRIPT="$1"
      shift
      ;;
  esac
done

SINCE_MS="null"
if [ "$HAS_SINCE" = 1 ]; then
  SINCE_MS=$(jq -n -r --arg s "$SINCE" '
    $s | capture("^(?<d>[0-9]{4}-[0-9]{2}-[0-9]{2})(T(?<t>[0-9]{2}:[0-9]{2}:[0-9]{2})(\\.(?<f>[0-9]+))?(?<z>Z|[+-][0-9]{2}:[0-9]{2})?)?$")
    | ((.d + "T" + (.t // "00:00:00") + "Z") | fromdateiso8601 * 1000)
      + ((("0." + (.f // "0")) | tonumber * 1000) | round)
      - (if .z == null or .z == "Z" then 0
         else ((.z[1:3] | tonumber) * 60 + (.z[4:6] | tonumber)) * 60000 * (if .z[0:1] == "-" then -1 else 1 end) end)
  ' 2>/dev/null)
  if [ -z "$SINCE_MS" ]; then
    echo "orchestrator-usage: invalid --since value: $SINCE (expected ISO-8601 such as 2026-11-03T10:00:00Z, with optional fractional seconds or +HH:MM offset, or YYYY-MM-DD)" >&2
    exit 1
  fi
fi

if [ -z "$TRANSCRIPT" ]; then
  PROJECTS_DIR="${HOME:-}/.claude/projects"
  if [ -n "${CLAUDE_CODE_SESSION_ID:-}" ]; then
    CANDIDATES=$(find "$PROJECTS_DIR" -mindepth 2 -maxdepth 2 -type f -name "$CLAUDE_CODE_SESSION_ID.jsonl" -printf '%T@ %p\n' 2>/dev/null | sort -nr)
    TRANSCRIPT=$(echo "$CANDIDATES" | head -n 1 | cut -d' ' -f2-)
    if [ -n "$TRANSCRIPT" ] && [ "$(echo "$CANDIDATES" | wc -l)" -gt 1 ]; then
      echo "orchestrator-usage: using $TRANSCRIPT (newest of several copies of this session)" >&2
    fi
    if [ -z "$TRANSCRIPT" ]; then
      echo "orchestrator-usage: no transcript for session $CLAUDE_CODE_SESSION_ID under $PROJECTS_DIR (pass a transcript path)" >&2
      exit 1
    fi
  else
    PROJECT_DIR="${CLAUDE_PROJECT_DIR:-$PWD}"
    TRANSCRIPT_DIR="$PROJECTS_DIR/${PROJECT_DIR//\//-}"
    if [ -d "$TRANSCRIPT_DIR" ]; then
      TRANSCRIPT=$(find "$TRANSCRIPT_DIR" -maxdepth 1 -type f -name '*.jsonl' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n 1 | cut -d' ' -f2-)
    fi
    if [ -z "$TRANSCRIPT" ]; then
      echo "orchestrator-usage: no transcript found under $TRANSCRIPT_DIR (pass a transcript path)" >&2
      exit 1
    fi
    echo "orchestrator-usage: using newest transcript $TRANSCRIPT (CLAUDE_CODE_SESSION_ID is unset)" >&2
  fi
fi

if [ ! -f "$TRANSCRIPT" ]; then
  echo "orchestrator-usage: transcript not found: $TRANSCRIPT" >&2
  exit 1
fi

jq -R -s -c --argjson from "$SINCE_MS" '
  def ms: (sub("\\.[0-9]+"; "") | fromdateiso8601 * 1000)
          + ((([capture("\\.(?<f>[0-9]+)") | .f][0] // "0") | ("0." + .) | tonumber * 1000 | round));
  def sum(f): [.[] | (.message.usage[f] // 0)] | add // 0;
  (split("\n") | map(fromjson? // empty)
   | map(select(.type == "assistant" and .message.id != null and (.isSidechain // false) == false))
   | group_by(.message.id) | map(last)
   | map(select($from == null or (.timestamp != null and (.timestamp | ms) >= $from)))) as $msgs
  | ($msgs | sum("input_tokens")) as $in
  | ($msgs | sum("output_tokens")) as $out
  | ($msgs | sum("cache_creation_input_tokens")) as $creation
  | ($msgs | sum("cache_read_input_tokens")) as $read
  | ($in + $out + $creation + $read) as $total
  | {turns: ($msgs | length),
     input_tokens: $in, output_tokens: $out,
     cache_creation_input_tokens: $creation, cache_read_input_tokens: $read,
     total_tokens: $total,
     cache_read_share: (if $total > 0 then $read / $total else 0 end),
     peak_context_tokens: ([$msgs[] | (.message.usage.input_tokens // 0) + (.message.usage.cache_creation_input_tokens // 0) + (.message.usage.cache_read_input_tokens // 0)] | max // 0)}
' "$TRANSCRIPT" || {
  echo "orchestrator-usage: could not read $TRANSCRIPT" >&2
  exit 1
}
