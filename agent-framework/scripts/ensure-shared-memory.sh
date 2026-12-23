#!/bin/bash
# SessionStart hook: guarantees the shared cross-project memory store
# (shared-memory) is cloned locally before any subagent's own
# pre-flight instructions try to read it.
#
# This replaces what used to be a purely instruction-only step in
# CLAUDE.md's "Session start checklist" -- a real, observed failure mode
# was a session skipping that manual check, which silently starved every
# subagent's shared-memory search for the entire session with zero signal
# that anything was wrong. This hook can't fix a network failure, but it
# removes "forgot to check" as a failure mode entirely, and prints a clear
# warning instead of silence when it can't self-heal.
#
# Deliberately soft-fail (always exits 0): a SessionStart hook blocking an
# entire session over a clone problem would be worse than starting with a
# visible warning. See CLAUDE.md's "Session start checklist" for the
# fallback (manual clone) this leaves in place.

set -u

SHARED_MEMORY_DIR="${SHARED_MEMORY_DIR:-$HOME/shared-memory}"
SHARED_MEMORY_URL="${SHARED_MEMORY_URL:-}"   # set this to your own shared-memory repo URL
CLONE_TIMEOUT="${CLONE_TIMEOUT:-120}"
LOCAL_VERSION_FILE="${LOCAL_VERSION_FILE:-.claude/AGENT_FRAMEWORK_VERSION}"
MARKER_FILE="${MARKER_FILE:-.claude/.agent_framework_version_advisory_last_shown}"

# A project may run both in the cloud (where SHARED_MEMORY_DIR's default,
# $HOME/shared-memory, is correct) and on a developer's own
# machine (e.g. via remote-control/mobile access), where that path doesn't
# exist and the clone actually lives under that machine's real home dir
# (e.g. /c/Users/<name>/shared-memory in Git Bash on Windows).
# Rather than hardcode a second absolute path, check
# $HOME/shared-memory too -- on the cloud box $HOME is /home/user,
# so this is a no-op duplicate of the primary path there, and on a local
# Windows/Mac/Linux checkout it resolves to wherever that machine's actual
# home directory is. First valid git repo found wins; if none is found we
# still only ever clone to the configured primary (SHARED_MEMORY_DIR),
# never to the fallback -- see "why not clone to the fallback" below.
SHARED_MEMORY_CANDIDATES="$SHARED_MEMORY_DIR"
if [ "${HOME:-}/shared-memory" != "$SHARED_MEMORY_DIR" ]; then
  SHARED_MEMORY_CANDIDATES="$SHARED_MEMORY_CANDIDATES
${HOME:-}/shared-memory"
fi

# Advisory only: compares this project's recorded agent-framework/framework
# version against the shared-memory repo's own VERSION file and prints a
# non-blocking note on a mismatch. Never fails or blocks the session --
# see agent-framework/README.md's "Versioning" section for what a mismatch
# does and doesn't mean, and CLAUDE.md's "Session start checklist" for how
# this project uses it. Silently no-ops if either file is missing (an older
# project that predates this check, or a fresh clone still in progress).
#
# Shares its "already shown this version" marker file with
# check-agent-framework-version.sh (the PreToolUse:Task|Agent hook that runs the
# same check before every subagent dispatch, for a session that spans
# shared-memory advancing mid-session) so a real gap gets shown
# once, not once here plus once more on the very next dispatch.
check_agent_framework_version() {
  [ -f "$LOCAL_VERSION_FILE" ] || return 0
  local local_version remote_version last_shown
  # Compare against origin/main, never the clone's checked-out branch (a
  # side branch is a version behind). Best-effort fetch, soft-fail.
  timeout 20 git -C "$SHARED_MEMORY_DIR" fetch -q origin main > /dev/null 2>&1 || true
  remote_version=$(git -C "$SHARED_MEMORY_DIR" show origin/main:VERSION 2>/dev/null | tr -d '[:space:]')
  if [ -z "$remote_version" ] && [ -f "$SHARED_MEMORY_DIR/VERSION" ]; then
    remote_version=$(tr -d '[:space:]' < "$SHARED_MEMORY_DIR/VERSION")
  fi
  local_version=$(tr -d '[:space:]' < "$LOCAL_VERSION_FILE")
  [ -n "$local_version" ] && [ -n "$remote_version" ] || return 0
  [ "$local_version" = "$remote_version" ] && return 0
  last_shown=""
  [ -f "$MARKER_FILE" ] && last_shown=$(tr -d '[:space:]' < "$MARKER_FILE")
  [ "$last_shown" = "$remote_version" ] && return 0
  echo "ensure-shared-memory: this project's agent-framework copy is at $local_version; shared-memory is at $remote_version. Not a problem by itself -- see agent-framework/README.md's \"Versioning\" section for what changed and whether to sync." >&2
  echo "$remote_version" > "$MARKER_FILE" 2>/dev/null || true
}

# Drain stdin (SessionStart hook JSON) -- this hook doesn't need any of its
# fields, but every hook must still consume stdin.
cat > /dev/null

# Check every candidate for an already-valid clone before considering a new
# clone at all. On a match, re-point SHARED_MEMORY_DIR at whichever
# candidate was actually found so the version check below (and anything a
# caller reads back from this script) looks at the real location rather
# than assuming the primary path.
while IFS= read -r candidate; do
  [ -n "$candidate" ] || continue
  if git -C "$candidate" rev-parse HEAD > /dev/null 2>&1; then
    SHARED_MEMORY_DIR="$candidate"
    echo "ensure-shared-memory: $SHARED_MEMORY_DIR already present, OK."
    check_agent_framework_version
    exit 0
  fi
done <<< "$SHARED_MEMORY_CANDIDATES"

# No valid clone at any candidate location. Only ever clone to the
# configured primary (SHARED_MEMORY_DIR) -- never to the $HOME fallback --
# because the primary is the one place every hook, script, and subagent in
# this project agrees to look first; cloning to whichever fallback happened
# to be checked would make the "real" location depend on candidate-list
# ordering instead of being a fixed, documented path.
if [ -e "$SHARED_MEMORY_DIR" ]; then
  # Something is there but isn't a working git repo. Only ever remove it
  # if it's empty or contains nothing but a dead .git dir -- never touch a
  # directory with unexpected content, in case it's someone's in-progress
  # work rather than a broken clone.
  CONTENTS=$(ls -A "$SHARED_MEMORY_DIR" 2>/dev/null)
  if [ -z "$CONTENTS" ] || [ "$CONTENTS" = ".git" ]; then
    rm -rf "$SHARED_MEMORY_DIR"
  else
    echo "ensure-shared-memory: WARNING -- $SHARED_MEMORY_DIR exists, is not a valid git repo, and contains unexpected content. Not touching it. Shared-memory reads will fail until this is resolved manually." >&2
    exit 0
  fi
fi

if [ -z "$SHARED_MEMORY_URL" ]; then
  echo "ensure-shared-memory: no shared-memory clone found at $SHARED_MEMORY_DIR and SHARED_MEMORY_URL is unset; skipping clone. Set SHARED_MEMORY_URL (settings.json env) to enable." >&2
  exit 0
fi

if timeout "$CLONE_TIMEOUT" git clone --depth 1 "$SHARED_MEMORY_URL" "$SHARED_MEMORY_DIR" > /dev/null 2>&1; then
  echo "ensure-shared-memory: cloned $SHARED_MEMORY_URL to $SHARED_MEMORY_DIR."
  check_agent_framework_version
  exit 0
fi

echo "ensure-shared-memory: WARNING -- could not clone $SHARED_MEMORY_URL to $SHARED_MEMORY_DIR (most likely this session has no access to that repo, otherwise a network issue or timeout after ${CLONE_TIMEOUT}s). Every subagent's shared-memory search will return nothing until this is retried manually: git clone --depth 1 $SHARED_MEMORY_URL $SHARED_MEMORY_DIR" >&2
exit 0
