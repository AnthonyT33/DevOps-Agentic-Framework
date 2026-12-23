#!/bin/bash
# PreToolUse hook (matcher: "Task|Agent", wired in .claude/settings.json):
# advisory-only check, before every subagent dispatch, of whether this
# project's vendored agent-framework/framework copy has fallen behind
# the shared-memory repo's current VERSION.
#
# ensure-shared-memory.sh already does this once, at SessionStart -- this
# hook exists because a session that runs many dispatches across a long
# backlog item (or several) can span shared-memory advancing
# mid-session, and SessionStart only fires once. Deliberately NOT a
# `git pull` on every dispatch -- that would make every single subagent
# call pay a network round-trip. Instead this reads `origin/main:VERSION`
# from the LOCAL shared-memory clone as ensure-shared-memory.sh last fetched
# it (never the clone's checked-out branch, which may be a side branch a
# version behind); only if that ref is missing does it fall back to the
# working-tree VERSION file. If the clone was never fetched this session,
# this can't see past that -- `git -C shared-memory fetch origin main`
# manually for a truly live comparison.
#
# Prints at most once per distinct remote version (tracked in a local
# marker file shared with ensure-shared-memory.sh's own check), not once
# per dispatch -- a real gap is worth surfacing, repeating the identical
# advisory before every single subagent call for the rest of the session
# is just noise. Always exits 0: advisory only, never blocks a dispatch.

set -u

SHARED_MEMORY_DIR="${SHARED_MEMORY_DIR:-$HOME/shared-memory}"
LOCAL_VERSION_FILE="${LOCAL_VERSION_FILE:-.claude/AGENT_FRAMEWORK_VERSION}"
MARKER_FILE="${MARKER_FILE:-.claude/.agent_framework_version_advisory_last_shown}"

# Drain stdin (PreToolUse hook JSON) -- this hook doesn't need any of its
# fields, but every hook must still consume stdin.
cat > /dev/null

# Same cloud-vs-local fallback as ensure-shared-memory.sh: on a developer's
# own machine (accessed via remote-control/mobile) the clone lives under
# that machine's real $HOME, not /home/user. See that script's matching
# comment for the full rationale.
if ! git -C "$SHARED_MEMORY_DIR" rev-parse HEAD > /dev/null 2>&1 \
  && [ "${HOME:-}/shared-memory" != "$SHARED_MEMORY_DIR" ] \
  && git -C "${HOME:-}/shared-memory" rev-parse HEAD > /dev/null 2>&1; then
  SHARED_MEMORY_DIR="${HOME:-}/shared-memory"
fi

# Prefer origin/main's VERSION (as last fetched); fall back to the file.
remote_version=$(git -C "$SHARED_MEMORY_DIR" show origin/main:VERSION 2>/dev/null | tr -d '[:space:]')
if [ -z "$remote_version" ] && [ -f "$SHARED_MEMORY_DIR/VERSION" ]; then
  remote_version=$(tr -d '[:space:]' < "$SHARED_MEMORY_DIR/VERSION")
fi

# Silently no-op if either version is missing: an older project that
# predates this check, a shared-memory clone that failed (already
# warned about by ensure-shared-memory.sh), or a fresh clone still in
# progress. This is advisory, not a substitute for those other checks.
[ -f "$LOCAL_VERSION_FILE" ] || exit 0
local_version=$(tr -d '[:space:]' < "$LOCAL_VERSION_FILE")
[ -n "$local_version" ] && [ -n "$remote_version" ] || exit 0
[ "$local_version" = "$remote_version" ] && exit 0

last_shown=""
[ -f "$MARKER_FILE" ] && last_shown=$(tr -d '[:space:]' < "$MARKER_FILE")
[ "$last_shown" = "$remote_version" ] && exit 0

echo "check-agent-framework-version: this project's agent-framework copy is at $local_version; shared-memory is at $remote_version. Not a problem by itself -- see agent-framework/README.md's \"Versioning\" section for what changed and whether to sync. (Shown once per new remote version, not on every dispatch.)" >&2
echo "$remote_version" > "$MARKER_FILE" 2>/dev/null || true

exit 0
