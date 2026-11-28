#!/bin/bash
# SessionStart hook: prints the curated "must-know before any task" digest from
# .claude/memory/session-start.md so an orchestrator sees the handful of
# environment and process gotchas that search-by-task would only surface if it
# already knew to look. Replaces a hand-written "environment gotchas" section of a session-handover
# file. The digest holds one line plus a memory id per item; this script
# warns about any id that no longer resolves, so the file cannot silently rot. Advisory only: always exits 0, never blocks a session.
set -u
ROOT="${CLAUDE_PROJECT_DIR:-.}"
DIGEST="$ROOT/.claude/memory/session-start.md"
SHARED="${SHARED_MEMORY_DIR:-$HOME/shared-memory}"
[ -d "$SHARED/memory" ] || SHARED="${HOME:-}/shared-memory"

[ -f "$DIGEST" ] || exit 0
cat "$DIGEST"

SHARED_OK=1
if [ ! -d "$SHARED/memory" ]; then
  SHARED_OK=0
  echo "session-start-digest: shared memory not present (clone may still be running); ids that live only in shared-memory were not checked"
fi

grep -oE '\[(proc|sem|ep|idea)-[0-9]{8}[A-Za-z0-9_-]*\]' "$DIGEST" | tr -d '[]' | sort -u | while read -r id; do
  found=$(find "$ROOT/.claude/memory" "$SHARED/memory" -name "$id.md" -print -quit 2>/dev/null)
  if [ -z "$found" ] && [ "$SHARED_OK" = 1 ]; then
    echo "session-start-digest: WARNING -- $id (listed above) does not resolve in the local or shared memory; fix or remove it in .claude/memory/session-start.md"
  fi
done
exit 0
