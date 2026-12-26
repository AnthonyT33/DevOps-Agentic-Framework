#!/bin/bash
# Confines the architect's Write/Edit to markdown files under docs/specs/ of
# the project. The architect writes its own spec file and returns only a short
# summary, which keeps the full spec text out of the orchestrator's context.
#
# Wired in .claude/settings.json (not agent frontmatter, which needs interactive
# workspace trust and silently never fires here) and scoped to the architect
# via the `agent_type` field on the PreToolUse payload; every other role,
# including the orchestrator (no agent_type), is allowed through.
#
# The path is normalised lexically (`.` and `..` collapsed, no symlink
# resolution) before the prefix check, so `docs/specs/../../x.md` and the
# sibling `docs/specs-evil/x.md` are both blocked.

INPUT=$(cat)

AGENT_TYPE=$(echo "$INPUT" | jq -r '.agent_type // empty' 2>/dev/null)
case "$AGENT_TYPE" in
  architect|architect-*) ;;
  *) exit 0 ;;
esac

block() {
  echo "Blocked: the architect may only write markdown (.md) files under docs/specs/. Write the spec to docs/specs/<NNNN>-<slug>.md." >&2
  exit 2
}

# Prints an absolute path with `.`, `..` and repeated slashes collapsed.
normalize() {
  # Accept Windows paths: backslashes become slashes and C:/x becomes /c/x (as Git Bash writes it).
  local path="${1//\\//}" part drive
  if [[ "$path" =~ ^([A-Za-z]):(/.*)?$ ]]; then
    drive=${BASH_REMATCH[1],,}
    path="/$drive${BASH_REMATCH[2]}"
  fi
  local -a out=()
  local IFS=/
  for part in $path; do
    case "$part" in
      ""|.) ;;
      ..) [ "${#out[@]}" -gt 0 ] && unset 'out[${#out[@]}-1]' ;;
      *) out+=("$part") ;;
    esac
  done
  echo "/${out[*]}"
}

FILE_PATH=$(echo "$INPUT" | jq -r '.tool_input.file_path // empty' 2>/dev/null)
[ -n "$FILE_PATH" ] || block

PROJECT_DIR=$(normalize "${CLAUDE_PROJECT_DIR:-$PWD}")
FILE_PATH=${FILE_PATH//\\//}
case "$FILE_PATH" in
  [A-Za-z]:/*) ABS_PATH=$(normalize "$FILE_PATH") ;;
  /*) ABS_PATH=$(normalize "$FILE_PATH") ;;
  *) ABS_PATH=$(normalize "$PROJECT_DIR/$FILE_PATH") ;;
esac

SPECS_DIR="${PROJECT_DIR%/}/docs/specs"
case "$ABS_PATH" in
  "$SPECS_DIR"/*.md) exit 0 ;;
  *) block ;;
esac
