#!/bin/bash
# Mechanical half of the end-of-slice cleanup (see .claude/skills/slice-cleanup/SKILL.md).
# Default is a DRY RUN that only reports. With --apply it removes every linked worktree whose work is all on
# origin/$BASE_BRANCH (default main), with its local branch, plus worktree-agent-* branches with no worktree
# that pass the same test. It never touches the main or current checkout, the base branch, a worktree locked by
# a live process, or a worktree or branch holding anything it cannot show is on the base.
#
# "On the base" means: the commit is an ancestor of it; or merging it would change nothing; or it is part of the
# head of a pull request merged into the base (needs gh), so work superseded before a squash merge counts.
# An uncommitted file counts when its content is on the base, or was in that merged history after the fork point.
#
# Usage: [BASE_BRANCH=main] scripts/slice-cleanup.sh [--apply]
set -u
APPLY=0
[ "${1:-}" = "--apply" ] && APPLY=1
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
FAIL=0
section() { printf '\n== %s ==\n' "$1"; }
# merged_pr_head COMMIT: print the head of a pull request, merged into the base, that contains COMMIT.
merged_pr_head() {
  command -v gh >/dev/null 2>&1 && [ -n "$REPO" ] || return 1
  local n mc head
  while read -r n mc head; do
    [ -n "$head" ] || continue
    git merge-base --is-ancestor "$mc" "$BASE" 2>/dev/null || continue
    git cat-file -e "$head^{commit}" 2>/dev/null || git fetch -q origin "refs/pull/$n/head" 2>/dev/null || continue
    git merge-base --is-ancestor "$1" "$head" 2>/dev/null && { echo "$head"; return 0; }
  done < <(gh api "repos/$REPO/commits/$1/pulls" --jq ".[] | select(.merged_at != null and .base.ref == \"$BASE_BRANCH\") | \"\(.number) \(.merge_commit_sha) \(.head.sha)\"" 2>/dev/null)
  return 1
}
# merged_into_base COMMIT: 0 if all its work is on $BASE. Sets MERGED_HOW, and PR_HEAD when a merged PR shows it.
merged_into_base() {
  MERGED_HOW=""; PR_HEAD=""
  if git merge-base --is-ancestor "$1" "$BASE" 2>/dev/null; then MERGED_HOW="merged"; return 0; fi
  local t; t=$(git merge-tree --write-tree "$BASE" "$1" 2>/dev/null)
  [ $? -eq 0 ] && [ "${t%%$'\n'*}" = "$(git rev-parse "$BASE^{tree}")" ] && { MERGED_HOW="squash-merged"; return 0; }
  PR_HEAD=$(merged_pr_head "$1") && { MERGED_HOW="in a merged PR"; return 0; }
  return 1
}
# merged_heads_since COMMIT: heads of pull requests merged into the base after COMMIT forked from it.
merged_heads_since() {
  command -v gh >/dev/null 2>&1 && [ -n "$REPO" ] || return 0
  local n mc head fork
  fork=$(git merge-base "$BASE" "$1" 2>/dev/null) || return 0
  while read -r n mc head; do
    [ -n "$head" ] || continue
    git merge-base --is-ancestor "$mc" "$BASE" 2>/dev/null || continue
    git merge-base --is-ancestor "$mc" "$fork" 2>/dev/null && continue
    git cat-file -e "$head^{commit}" 2>/dev/null || git fetch -q origin "refs/pull/$n/head" 2>/dev/null || continue
    echo "$head"
  done < <(gh api "repos/$REPO/pulls?state=closed&base=$BASE_BRANCH&sort=updated&direction=desc&per_page=50" --jq '.[] | select(.merged_at != null) | "\(.number) \(.merge_commit_sha) \(.head.sha)"' 2>/dev/null)
}
# landed_file WORKTREE COMMIT PATH: 0 if the uncommitted state of PATH is already on the base.
landed_file() {
  local want have fork
  have=$(git rev-parse -q --verify "$BASE:$3" 2>/dev/null)
  if [ ! -e "$1/$3" ]; then [ -z "$have" ]; return; fi
  want=$(git -C "$1" hash-object -- "$3" 2>/dev/null) || return 1
  [ "$want" = "$have" ] && return 0
  fork=$(git merge-base "$BASE" "$2" 2>/dev/null) || return 1
  # Only history after the fork point: reverting a file to an older version is still unlanded work.
  git log --format= --raw --no-abbrev --no-renames "$BASE" ${PR_HEAD:+"$PR_HEAD"} $(merged_heads_since "$2") "^$fork" -- "$3" 2>/dev/null |
    awk -v w="$want" '$4 == w { found=1 } END { exit !found }'
}

section "Fetch"
BASE_BRANCH="${BASE_BRANCH:-main}"
git fetch -q origin "$BASE_BRANCH" 2>&1 | tail -1
BASE="origin/$BASE_BRANCH"
git rev-parse --verify -q "$BASE" >/dev/null || { echo "slice-cleanup: no $BASE (set BASE_BRANCH)" >&2; exit 2; }
CUR=$(git rev-parse --abbrev-ref HEAD)
REPO=$(git remote get-url origin 2>/dev/null | sed -E 's#^.*github\.com[:/]##; s#\.git$##')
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

section "Worktrees"
REMOVED=0; KEPT=0
keep() { echo "KEEP ($1)  $2"; KEPT=$((KEPT+1)); }
MAIN_WT=""; HERE=$(git rev-parse --show-toplevel)
while IFS= read -r line; do
  case "$line" in
    "worktree "*) wt="${line#worktree }" ;;
    "HEAD "*) sha="${line#HEAD }"; br=""; lock="" ;;
    "branch "*) br="${line#branch refs/heads/}" ;;
    locked*) lock="${line#locked}"; lock="${lock# }"; lock="${lock:-no reason given}" ;;
    "")
      [ -n "$wt" ] || continue
      [ -z "$MAIN_WT" ] && { MAIN_WT="$wt"; wt=""; continue; }
      [ "$wt" = "$HERE" ] && continue
      [ -d "$wt" ] || { echo "stale entry (directory gone; --apply prunes it)  $wt"; continue; }
      label="$wt (${br:-detached HEAD})"
      [ "$br" = "$BASE_BRANCH" ] && { keep "base branch checked out" "$label"; continue; }
      pid=$(printf '%s' "$lock" | sed -n 's/.*pid[ =:]*\([0-9][0-9]*\).*/\1/p')
      if [ -n "$lock" ] && { [ -z "$pid" ] || kill -0 "$pid" 2>/dev/null; }; then
        keep "locked: $lock; unlock it if its agent has finished" "$label"; continue
      fi
      merged=0; merged_into_base "$sha" && merged=1
      dirty=""; landed=0
      while IFS= read -r st; do
        f="${st:3}"
        case "/$f/" in */node_modules/*) continue ;; esac
        if landed_file "$wt" "$sha" "$f"; then landed=$((landed+1)); else dirty="${dirty}${st}"$'\n'; fi
      done < <(git -C "$wt" -c core.quotePath=false status --porcelain --no-renames --untracked-files=all 2>/dev/null)
      if [ $merged -eq 1 ] && [ -z "$dirty" ]; then
        note=" [$MERGED_HOW]"; [ $landed -gt 0 ] && note="$note [$landed uncommitted file(s) already on the base]"
        if [ $APPLY -eq 0 ]; then
          echo "would remove  $label$note"
        else
          [ -n "$lock" ] && git worktree unlock "$wt" 2>/dev/null
          # --force only because every uncommitted file was shown above to be landed (or is node_modules)
          if git worktree remove --force "$wt" 2>/dev/null && { [ -z "$br" ] || git branch -D "$br" >/dev/null 2>&1; }; then
            echo "removed  $label$note"
          else
            echo "FAILED to remove  $label"; FAIL=1; continue
          fi
        fi
        REMOVED=$((REMOVED+1))
      else
        why="$(git rev-list --count "$BASE..$sha" 2>/dev/null) commit(s) ahead"
        [ $merged -eq 1 ] && why="commits are on the base"
        [ -n "$dirty" ] && why="$why, $(printf '%s' "$dirty" | grep -c .) uncommitted file(s) not on the base"
        keep "$why" "$label"
        [ -n "$dirty" ] && printf '%s' "$dirty" | sed 's/^/    /' | head -8
      fi
      wt="" ;;
  esac
done < <(git worktree list --porcelain; echo)
[ $APPLY -eq 1 ] && git worktree prune
echo "$REMOVED on the base, $KEPT kept"
[ $KEPT -gt 0 ] && echo "A KEPT worktree holds something not shown to be on $BASE, or is locked. Land or discard that work, then re-run."

section "Agent branches without a worktree"
ORPH=0
while IFS= read -r ob; do
  [ -z "$ob" ] && continue
  [ "$ob" = "$CUR" ] && continue
  git worktree list --porcelain | grep -qxF "branch refs/heads/$ob" && continue
  ORPH=$((ORPH+1))
  if merged_into_base "$ob"; then
    if [ $APPLY -eq 1 ]; then
      git branch -D "$ob" >/dev/null 2>&1 && echo "deleted branch  $ob [$MERGED_HOW]" || { echo "FAILED to delete  $ob"; FAIL=1; }
    else
      echo "would delete branch  $ob [$MERGED_HOW]"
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
if command -v gh >/dev/null 2>&1 && [ -n "$REPO" ] && PRS=$(gh api "repos/$REPO/pulls?state=open&per_page=100" --jq '.[] | select(.user.login | test("dependabot") | not) | "  #\(.number) \(.head.ref): \(.title)"' 2>/dev/null); then
  [ -n "$PRS" ] && { echo "open PRs (dependabot excluded); confirm none belongs to this slice:"; echo "$PRS"; } || echo "no open PRs (dependabot excluded)"
else
  echo "gh unavailable: list the open PRs with the GitHub tools and confirm none belongs to this slice."
fi
git branch -r | grep -v -e worktree -e dependabot -e HEAD -e "origin/$BASE_BRANCH\$" -e "origin/$CUR$" | sed 's/^/  remote branch: /'

section "Result"
[ $FAIL -eq 0 ] && echo "READY: nothing left behind" || echo "NOT READY: fix the items flagged above"
exit $FAIL
