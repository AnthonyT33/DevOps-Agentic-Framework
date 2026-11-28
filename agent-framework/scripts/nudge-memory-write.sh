#!/bin/bash
# Stop hook: a one-shot, best-effort nudge if this session's branch has
# committed changes outside .claude/memory/ but none inside it, and the
# session is about to end.
#
# This does NOT replace CLAUDE.md's step 6 instruction (write new memory
# entries after a reviewer APPROVE) -- it's the same relationship the
# dispatch-neutrality hook has to the dispatch-prompt conventions: a
# mechanical backstop for a step the project's own docs admit is "easy to
# silently skip," not a claim that a shell heuristic can judge whether
# something was actually worth keeping. It cannot tell "nothing here was
# worth recording" (a legitimate reason to skip) from "forgot" -- only a
# human/orchestrator can. So it interrupts once per session to force that
# judgment call to be made consciously, then gets out of the way.
#
# One-shot via a session-keyed marker file: blocks (exit 2) the first time
# its condition is met in a given session, then allows every subsequent
# Stop in that same session regardless, so a deliberate "nothing worth
# keeping, proceeding" decision can't loop.

set -u

INPUT=$(cat)
SESSION_ID=$(echo "$INPUT" | jq -r '.session_id // "unknown"' 2>/dev/null)
MARKER="/tmp/.memory-nudge-acked-${SESSION_ID}"

[ -f "$MARKER" ] && exit 0

# Only meaningful inside a git repo with a real upstream to diff against.
git rev-parse --is-inside-work-tree > /dev/null 2>&1 || exit 0

BASE=$(git merge-base HEAD origin/main 2>/dev/null || git merge-base HEAD main 2>/dev/null)
[ -z "$BASE" ] && exit 0

CHANGED=$(git diff --name-only "$BASE"...HEAD 2>/dev/null; git status --porcelain --untracked-files=all 2>/dev/null | awk '{print $2}')
[ -z "$CHANGED" ] && exit 0

NON_MEMORY_CHANGES=$(echo "$CHANGED" | grep -v '^\.claude/memory/' | grep -v '^$')
MEMORY_CHANGES=$(echo "$CHANGED" | grep '^\.claude/memory/' | grep -v '^$')

# Second check: a new or changed episodic entry that the memory root's own
# config requires slice stats on (validate.py decides; it is silent when the
# root has no such config).
TOPLEVEL=$(git rev-parse --show-toplevel 2>/dev/null)
VALIDATOR="${TOPLEVEL}/.claude/memory/scripts/validate.py"
EPISODIC_FILES=()
while IFS= read -r rel; do
  [ -n "$rel" ] && [ -f "${TOPLEVEL}/${rel}" ] && EPISODIC_FILES+=("${TOPLEVEL}/${rel}")
done < <(echo "$CHANGED" | grep '^\.claude/memory/episodic/.*\.md$' | sort -u)

if [ -n "$TOPLEVEL" ] && [ -f "$VALIDATOR" ] && [ "${#EPISODIC_FILES[@]}" -gt 0 ]; then
  STATS_OUT=$(python3 -I "$VALIDATOR" --stats-block-only "${TOPLEVEL}/.claude/memory" "${EPISODIC_FILES[@]}" 2>/dev/null)
  STATS_STATUS=$?
  if [ "$STATS_STATUS" -eq 1 ]; then
    touch "$MARKER"
    {
      echo "Before ending: a new or changed episodic entry is missing the per-slice usage stats this memory root requires:"
      echo "$STATS_OUT"
      echo "Fix: paste the output of 'stats.py <memory_root> dispatch-summary --since <slice_started_at>' (dispatch_usage) and 'log --since <slice_started_at>' (memory_queries_run), or add stats_unavailable: \"<reason>\" if no usage was logged. (This check won't repeat this session.)"
    } >&2
    exit 2
  fi
fi

if [ -n "$NON_MEMORY_CHANGES" ] && [ -z "$MEMORY_CHANGES" ]; then
  touch "$MARKER"
  echo "Before ending: this session changed files outside .claude/memory/ but wrote no new memory entries. Per CLAUDE.md step 6, that's fine ONLY if nothing from this task is actually worth keeping -- confirm that's a deliberate call, not an oversight, before stopping. (This nudge won't repeat this session.)" >&2
  exit 2
fi

exit 0
