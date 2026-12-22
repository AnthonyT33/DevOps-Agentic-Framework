#!/bin/bash
# Mechanical half of the end-of-slice cleanup (see .claude/skills/slice-cleanup/SKILL.md).
# Default is a DRY RUN that only reports. With --apply it removes agent worktrees (and their
# local branches) that are fully merged into origin/$BASE_BRANCH (default main) and have no uncommitted changes
# beyond files already identical on the base (a subagent's output that the orchestrator applied to the shared
# checkout and landed). It also removes agent branches that have no worktree and are fully merged.
# It never touches an unmerged worktree or branch, the current checkout or the designated branch.
#
# Usage: [BASE_BRANCH=main] scripts/slice-cleanup.sh [--apply]
set -u
APPLY=0
[ "${1:-}" = "--apply" ] && APPLY=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
FAIL=0
section() { printf '\n== %s ==\n' "$1"; }
# merged_into_base BRANCH: 0 if BRANCH is an ancestor of $BASE, or if merging it into $BASE would change
# nothing (a squash-merged or cherry-picked branch; git 2.38+ merge-tree). Sets MERGED_HOW.
merged_into_base() {
  MERGED_HOW=""
  if git merge-base --is-ancestor "$1" "$BASE" 2>/dev/null; then MERGED_HOW="merged"; return 0; fi
  local t; t=$(git merge-tree --write-tree "$BASE" "$1" 2>/dev/null) || return 1
  [ "${t%%$'\n'*}" = "$(git rev-parse "$BASE^{tree}")" ] && { MERGED_HOW="squash-merged"; return 0; }
  return 1
}

section "Fetch"
BASE_BRANCH="${BASE_BRANCH:-main}"
git fetch -q origin "$BASE_BRANCH" 2>&1 | tail -1
BASE="origin/$BASE_BRANCH"
git rev-parse --verify -q "$BASE" >/dev/null || { echo "slice-cleanup: no $BASE (set BASE_BRANCH)" >&2; exit 2; }
CUR=$(git rev-parse --abbrev-ref HEAD)
echo "base $BASE at $(git rev-parse --short $BASE); current branch $CUR"

section "Current checkout"
DIRTY=$(git status --porcelain)
[ -n "$DIRTY" ] && { echo "UNCOMMITTED CHANGES:"; echo "$DIRTY"; FAIL=1; } || echo "clean"
UNPUSHED=$(git log --oneline "origin/$CUR..HEAD" 2>/dev/null)
[ -n "$UNPUSHED" ] && { echo "UNPUSHED COMMITS:"; echo "$UNPUSHED"; FAIL=1; } || echo "nothing unpushed"
if git merge-base --is-ancestor HEAD "$BASE" 2>/dev/null; then
  echo "branch is fully merged into $BASE (restart it from $BASE for the next slice)"
else
  echo "note: branch has pushed commits not in $BASE (housekeeping rides with the next slice or a PR)"
fi

section "Agent worktrees"
REMOVED=0; KEPT=0
for wt in .claude/worktrees/agent-*; do
  [ -d "$wt" ] || continue
  br=$(git -C "$wt" rev-parse --abbrev-ref HEAD 2>/dev/null) || continue
  [ "$wt" = "$(realpath --relative-to=. "$PWD" 2>/dev/null)" ] && continue
  # Uncommitted files already identical on the base are landed work, not pending work.
  dirty=""; landed=0
  while IFS= read -r line; do
    f="${line:3}"
    [ "$f" = "node_modules" ] && continue
    if [ -f "$wt/$f" ] && [ "$(git rev-parse -q --verify "$BASE:$f" 2>/dev/null)" = "$(git hash-object "$wt/$f")" ]; then
      landed=$((landed+1))
    else
      dirty="${dirty}${line}"$'\n'
    fi
  done < <(git -C "$wt" status --porcelain --untracked-files=all 2>/dev/null)
  note=""; [ "$landed" -gt 0 ] && note=" [$landed file(s) already on the base]"
  if merged_into_base "$br" && [ -z "$dirty" ]; then
    note="$note [$MERGED_HOW]"
    DEL=-d; [ "$MERGED_HOW" = squash-merged ] && DEL=-D   # -d refuses a squash-merged branch; its content is verified on the base
    if [ $APPLY -eq 1 ]; then
      # --force only because the dirty check above already passed (untracked node_modules and files already on the base are the allowed leftovers)
      if git worktree remove --force "$wt" 2>/dev/null && git branch "$DEL" "$br" >/dev/null 2>&1; then
        echo "removed  $wt ($br)$note"
      else
        echo "FAILED to remove  $wt ($br)"; FAIL=1; KEPT=$((KEPT+1)); REMOVED=$((REMOVED-1))
      fi
    else
      echo "would remove  $wt ($br)$note"
    fi
    REMOVED=$((REMOVED+1))
  else
    ahead=$(git rev-list --count "$BASE..$br" 2>/dev/null)
    ndirty=$(printf '%s' "$dirty" | grep -c .)
    echo "KEEP ($ahead commit(s) ahead${dirty:+, $ndirty uncommitted file(s) differ from the base})  $wt ($br)"
    [ -n "$dirty" ] && printf '%s' "$dirty" | sed 's/^/    /' | head -8
    KEPT=$((KEPT+1))
  fi
done
[ $APPLY -eq 1 ] && git worktree prune
echo "$REMOVED merged, $KEPT kept for manual review"
[ $KEPT -gt 0 ] && echo "Review each KEPT worktree (git log $BASE..<branch>; git -C <wt> diff) before deleting it by hand. Once its output is verified on $BASE, reset it (git -C <wt> checkout -- . && git -C <wt> clean -fdq -e node_modules) and re-run."

section "Agent branches without a worktree"
ORPH=0
while IFS= read -r ob; do
  [ -z "$ob" ] && continue
  [ "$ob" = "$CUR" ] && continue
  git worktree list --porcelain | grep -q "^branch refs/heads/$ob\$" && continue
  ORPH=$((ORPH+1))
  if merged_into_base "$ob"; then
    DEL=-d; [ "$MERGED_HOW" = squash-merged ] && DEL=-D
    if [ $APPLY -eq 1 ]; then
      git branch "$DEL" "$ob" >/dev/null 2>&1 && echo "deleted $MERGED_HOW branch  $ob" || { echo "FAILED to delete  $ob"; FAIL=1; }
    else
      echo "would delete $MERGED_HOW branch  $ob"
    fi
  else
    echo "KEEP branch $ob ($(git rev-list --count "$BASE..$ob") commit(s) ahead, $(git cherry "$BASE" "$ob" | grep -c '^+') not patch-equivalent on $BASE, last commit $(git log -1 --format=%cs "$ob"))"
  fi
done < <(git for-each-ref --format='%(refname:short)' 'refs/heads/worktree-agent-*')
[ $ORPH -eq 0 ] && echo "none"

section "Usage sweep"
scripts/sweep-subagent-usage.sh --all 2>&1 | tail -2

section "Slice stats (persisted into the episodic entry)"
# The sweep only fills the gitignored usage log. `stats.py rollup` reads the
# `dispatch_usage:` frontmatter line of each episodic entry, so the line must be
# pasted in. Print it for the orchestrator, and flag an entry that lacks it.
MEM=.claude/memory
# Entries live in episodic/ or episodic/<YYYY-MM>/; the newest is the last by file name (ep-YYYYMMDD-...).
LATEST=$(ls $MEM/episodic/*.md $MEM/episodic/*/*.md 2>/dev/null | awk -F/ '{print $NF" "$0}' | sort | tail -1 | cut -d' ' -f2-)
if [ -n "$LATEST" ] && [ -f $MEM/scripts/stats.py ]; then
  if grep -q '^stats_unavailable:' "$LATEST"; then
    echo "slice entry: $LATEST (stats_unavailable recorded)"
  else
    SLICE_START=$(sed -n 's/^slice_started_at:[[:space:]]*"\{0,1\}\([^"]*\)"\{0,1\}[[:space:]]*$/\1/p' "$LATEST" | head -1)
    if [ -n "$SLICE_START" ]; then
      echo "slice entry: $LATEST (slice_started_at $SLICE_START)"
      echo "paste into its frontmatter (replace any existing dispatch_usage line):"
      python3 $MEM/scripts/stats.py $MEM dispatch-summary --since "$SLICE_START" 2>&1 | sed 's/^/  /'
    else
      echo "$LATEST has no slice_started_at: add it, then run"
      echo "  python3 $MEM/scripts/stats.py $MEM dispatch-summary --since <slice_started_at>"
      FAIL=1
    fi
    grep -q '^dispatch_usage:' "$LATEST" || {
      echo "latest episodic entry has neither dispatch_usage nor stats_unavailable: $LATEST"; FAIL=1; }
  fi
fi

section "Backbone map"
if [ -f scripts/backbone_map.py ]; then
  python3 scripts/backbone_map.py --check 2>&1 | tail -3
  [ "${PIPESTATUS[0]}" -eq 0 ] || FAIL=1
else
  echo "scripts/backbone_map.py is missing: the backbone map is required (see agent-framework/README.md)"
  FAIL=1
fi

if [ -f scripts/journey_map.py ]; then
  section "Journey map (report only; JOURNEY_MAP_GATE=1 makes a stale map NOT READY)"
  python3 scripts/journey_map.py --check 2>&1 | grep -E '^(stale|journey_map|journey map)' | head -8
  [ "${PIPESTATUS[0]}" -ne 0 ] && [ "${JOURNEY_MAP_GATE:-0}" = 1 ] && FAIL=1
fi

section "Memory store"
python3 .claude/memory/scripts/build_index.py .claude/memory 2>&1 | tail -1
python3 .claude/memory/scripts/validate.py .claude/memory 2>&1 | tail -2
git status --porcelain .claude/memory | grep -q . && { echo "memory index changed: commit it"; FAIL=1; }

section "Open PRs and branches (check by hand)"
REPO=$(git remote get-url origin 2>/dev/null | sed -E 's#^.*github\.com[:/]##; s#\.git$##')
if command -v gh >/dev/null 2>&1 && [ -n "$REPO" ] && PRS=$(gh api "repos/$REPO/pulls?state=open&per_page=100" --jq '.[] | select(.user.login | test("dependabot") | not) | "  #\(.number) \(.head.ref): \(.title)"' 2>/dev/null); then
  [ -n "$PRS" ] && { echo "open PRs (dependabot excluded); confirm none belongs to this slice:"; echo "$PRS"; } || echo "no open PRs (dependabot excluded)"
else
  echo "gh unavailable: list the open PRs with the GitHub tools and confirm none belongs to this slice."
fi
git branch -r | grep -v -e worktree -e dependabot -e HEAD -e "origin/$BASE_BRANCH\$" -e "origin/$CUR$" | sed 's/^/  remote branch: /'

section "Result"
[ $FAIL -eq 0 ] && echo "READY: nothing left behind" || echo "NOT READY: fix the items flagged above"
exit $FAIL
