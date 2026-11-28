#!/usr/bin/env python3
"""Summarize memory-search usage: either one session's raw query log, or the
durable running totals rolled up from committed episodic entries. Also
summarizes the separate per-dispatch usage log (see `dispatch` mode below).

Usage:
    python stats.py <memory_root> log [--since <ISO ts>]  # this session's .search_log.jsonl
    python stats.py <memory_root> rollup              # cumulative, from episodic frontmatter
    python stats.py <memory_root> dispatch            # this session's .dispatch_log.jsonl + .dispatch_usage_log.jsonl
    python stats.py <memory_root> dispatch-summary [--since <ISO ts>]  # per-role usage, ready to paste into an episodic entry

`--since` (only on `log` and `dispatch-summary`) counts just the log lines
whose `ts` is at or after that instant; a value without an offset is read as
UTC. Without it the numbers are session-cumulative and a warning says so on
stderr -- pass the slice's `slice_started_at` so one slice's entry does not
absorb earlier slices' usage.

Two different questions, two different data sources:

- `log` reads `<memory_root>/.search_log.jsonl`, written by every `search.py`
  call in the current checkout. It is LOCAL and NOT committed (gitignored) --
  it answers "what did this task's searches look like right now," and is
  gone once the checkout is discarded. Use it right before writing a new
  episodic entry, to fill in that entry's `memory_queries_run`/
  `memory_queries_with_hits` frontmatter fields.
- `rollup` reads every episodic entry's frontmatter for those same fields
  (once an orchestrator has written them) and sums them. This is the
  durable, committed, cross-session view -- "stats over time" -- since it
  only depends on what previous tasks already wrote into their own episodic
  entries, not on any raw log surviving between sessions.

The same local-vs-durable split applies to dispatch usage (real per-role
token/duration numbers, see the "Token accounting" doc): `dispatch` and
`dispatch-summary` both read the current checkout's own
`.dispatch_usage_log.jsonl` (local, gitignored, gone once the checkout
ends -- same reason `.search_log.jsonl` never gets committed). `rollup`
now ALSO reads every episodic entry's `dispatch_usage` frontmatter field
(a JSON-encoded string, one flat scalar per this format's own
constraints -- see `_common.py`'s docstring on why frontmatter can't nest
maps directly) and aggregates it into a durable, cross-session,
per-role view -- including a time-ordered per-entry breakdown, so a trend
("did agents get faster after a workflow change") is visible directly in
`rollup`'s own output, not just a single running average.

Per-role usage totals can look populated (a real `total_tokens` sum) while
the `input_tokens`/`output_tokens`/`cache_*` sub-fields are all zero --
that is not a bug in this script, it means every dispatch this project
recorded for that role happened to be BACKGROUND (`run_in_background:
true`), which structurally can never carry the input/output/cache
breakdown in this environment (see the Token accounting doc's own
explanation of why). Confirmed live 2026-09-27: only a FOREGROUND
dispatch's `PostToolUse` hook payload carries real `usage.*` numbers; a
background dispatch's own task-notification `<usage>` block has only a
coarse `subagent_tokens` total, no breakdown, no matter how the
aggregation code is written. `dispatch-summary`/`rollup` now also track
and report each role's `sources` split (`posttooluse_foreground` vs.
`orchestrator_notification` dispatch counts) precisely so this is visible
at a glance instead of silently assumed -- see each mode's own output.

A third source, `subagent_transcript`, is appended by the SubagentStop hook
from the subagent's own transcript and carries a full breakdown for any
dispatch, background included. Its lines are cumulative, so a resumed agent
gets a new line each time. `dispatch` and `dispatch-summary` collapse
entries sharing a real `agent_id` (not empty or "unknown") to the richest
source: subagent_transcript (largest `total_tokens` line only), then
posttooluse_foreground, then orchestrator_notification. `rollup` leaves out a role's figures in an entry
whose (role, count, total_tokens) repeat an earlier entry's (by `created`),
and says so in its stderr WARNING.

Neither mode sees the ORCHESTRATOR's own token usage; `orchestrator-usage.sh`
reads it from the session transcript (total and cache breakdown per turn,
optionally from a `--since` instant), and `sweep-subagent-usage.sh` backfills
`subagent_transcript` lines for any dispatch whose SubagentStop hook missed.
The harness's periodic `<total_tokens>N tokens left</total_tokens>`
system-reminder gives a rougher directional estimate: an orchestrator that
notes the count at a slice's start and end can record the delta as the
optional `orchestrator_tokens_delta` frontmatter field on that slice's
episodic entry (a plain integer, same flat-scalar convention as
`memory_queries_run`). `rollup` sums this across every entry that recorded
it, giving a durable, cross-session view of the orchestrator's own
overhead alongside the subagent dispatch totals it already tracked.
The separate optional `orchestrator_usage_tokens` field (an integer: the
transcript total from `orchestrator-usage.sh`, cache reads included) is
summed on its own line and never added to the delta figure.

`dispatch-summary`/`rollup`'s duration numbers (p50/p90/max/avg) are
TRIMMED, not raw, as of 2026-09-27 -- they exclude two dispatch shapes that
don't represent real throughput for genuine work:

- **"stalled"**: duration > 3x that role's own median duration this
  session. This is the shape a silent, unanswered permission prompt
  produces (confirmed via a real incident: one such stall inflated a
  role's average duration roughly 4x before being caught by hand) -- the
  dispatch eventually did real work and its TOKEN count is left alone, but
  counting hours of idle waiting as "duration" makes the loop look far
  slower than it actually runs.
- **"aborted"**: duration under 15 seconds AND (for a foreground dispatch
  with a real usage breakdown) fewer than 50 output tokens -- the shape of
  a dispatch that loaded its context and got killed/restarted before
  producing any real work. Excluded from BOTH duration and a separate
  `total_tokens_excluding_aborted` figure, since counting an aborted
  dispatch's tokens as if real work happened overstates cost-per-unit-of-
  work even though the tokens were genuinely spent (context-loading cache
  writes aren't free). The plain `total_tokens` field is left as the raw,
  unfiltered total either way -- real money was spent regardless of
  whether the dispatch produced anything, and that's still the right
  number for "what did this cost," just not for "cost per completed
  slice." A background dispatch (no usage breakdown available) is
  classified on duration alone, at lower confidence -- noted in the
  output, not hidden.

Both classifications happen once, in `dispatch-summary`, against this
session's own raw per-dispatch records (the only place raw individual
durations still exist) -- `rollup` only ever sees the already-classified,
already-trimmed per-role sums baked into each episodic entry's
`dispatch_usage` frontmatter, so it cannot reclassify retroactively.
Entries committed before 2026-09-27 have no `excluded`/`normal_count`
fields at all; `rollup` treats a missing `normal_count` as "no exclusions
recorded" (falls back to the raw `count`) rather than erroring, so old
entries keep their original (untrimmed) meaning instead of being silently
reinterpreted.

`rollup` also prints four derived stats built mostly from data already
tracked (see each one's own inline caveat for exactly what it's a proxy
for, not an audited figure): tokens per shipped slice (grand total /
episodic-entry count), first-round APPROVE rate (fraction of slices where
`reviewer` was dispatched exactly once), model-escalation frequency (share
of `test-writer`/`implementer`/`architect` dispatches that ran on a
stronger model than that role's normal pinning -- see the dev-workflow-loop
skill's "Model notes"), and wall-clock time per slice, which needs one new
optional field: `slice_started_at` (an ISO-8601 timestamp, recorded when a
slice's first dispatch goes out) -- `rollup` computes the elapsed time
against the entry's own `created` field itself, no delta math required
from the orchestrator (unlike `orchestrator_tokens_delta`, which has no
second timestamp to compute against).

Neither mode measures "usefulness" directly -- that is a judgment call, not
a mechanical count. `memory_entries_used` (frontmatter on an episodic entry,
filled in from what subagents self-reported actually informed their work)
is the closest proxy: it says which specific entries a task's own subagents
say they drew on, distinct from ones that merely scored in a search.
Compare it by hand against a search log's `top_hit_ids` if you want to see
how often a surfaced hit ends up self-reported as used -- this script does
not compute that ratio automatically, since a low match rate could mean
either "the search isn't finding the right things" or "the subagent read
the hit and correctly judged it irrelevant," and those need a human/agent
to tell apart, not a formula.
"""

import json
import math
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402

LOG_FILENAME = ".search_log.jsonl"
DISPATCH_LOG_FILENAME = ".dispatch_log.jsonl"
DISPATCH_USAGE_LOG_FILENAME = ".dispatch_usage_log.jsonl"
DUPLICATE_QUERY_JACCARD_THRESHOLD = 0.6
_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Duration/token-outlier classification (see the module docstring's own
# section on this) -- shared by `dispatch` and `dispatch-summary` so both
# session-local views agree with what gets persisted into `dispatch_usage`.
STALL_DURATION_MULTIPLE = 3
ABORT_DURATION_MS = 15_000
ABORT_OUTPUT_TOKENS = 50


# Per-role escalation indicator: a substring that, when found in a
# dispatch's recorded `model`, means that dispatch ran ABOVE that role's
# normal pinned model -- see the dev-workflow-loop skill's "Model notes"
# section (test-writer/implementer are normally sonnet, escalated to
# opus; architect is normally opus, escalated one step further to
# fable). Reviewer has no documented further-escalation path beyond its
# own opus pinning, so it's intentionally absent here.
ROLE_ESCALATION_INDICATOR = {
    "test-writer": "opus",
    "implementer": "opus",
    "architect": "fable",
}


def _parse_iso(ts):
    """Parse an ISO-8601 timestamp (with or without a trailing 'Z') into a
    timezone-aware datetime, or None if `ts` is missing/unparseable. Never
    raises -- a malformed timestamp in one entry shouldn't crash a rollup
    over every other entry.
    """
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _parse_since(value):
    """Parse a --since value into an aware datetime (naive means UTC), or None."""
    dt = _parse_iso(value) if isinstance(value, str) else None
    if dt is not None and dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _apply_since(entries, since, what):
    """Keep only log lines at or after `since`; warn on stderr either way."""
    if since is None:
        print(
            f"warning: no --since given; these {what} numbers are session-cumulative "
            "(every line in the log, not just this slice). Pass --since <slice_started_at>.",
            file=sys.stderr,
        )
        return entries
    kept = []
    unusable = 0
    for e in entries:
        ts = _parse_since(e.get("ts"))
        if ts is None:
            unusable += 1
        elif ts >= since:
            kept.append(e)
    if unusable:
        print(
            f"warning: excluded {unusable} {what} line(s) without a parseable ts "
            "(cannot be placed inside the --since window).",
            file=sys.stderr,
        )
    return kept


def _empty_window_message(what, since_text):
    return (
        f"No {what} lines at or after --since {since_text}. Nothing to paste: record "
        'stats_unavailable: "<reason>" on the episodic entry instead.'
    )


USAGE_SOURCE_RANK = {"subagent_transcript": 3, "posttooluse_foreground": 2, "orchestrator_notification": 1}
BREAKDOWN_SOURCES = ("subagent_transcript", "posttooluse_foreground")


def _dedupe_by_agent(entries):
    """Drop entries for an agent_id that a richer source also logged, so one
    dispatch seen by several loggers counts once. Transcript lines are
    cumulative, so only the largest one per agent_id is kept. Entries without
    a usable agent_id, and repeats from another richest source, are all kept."""
    def rank(e):
        return USAGE_SOURCE_RANK.get(e.get("source"), 0)

    def has_id(e):
        return bool(e.get("agent_id")) and e.get("agent_id") != "unknown"

    best = {}
    for e in entries:
        if has_id(e):
            best[e["agent_id"]] = max(best.get(e["agent_id"], 0), rank(e))
    kept = [(i, e) for i, e in enumerate(entries) if not has_id(e) or rank(e) == best[e["agent_id"]]]
    latest = {}
    for i, e in kept:
        if has_id(e) and e.get("source") == "subagent_transcript":
            key = (e.get("total_tokens") or 0, i)
            if e["agent_id"] not in latest or key > latest[e["agent_id"]]:
                latest[e["agent_id"]] = key
    return [
        e for i, e in kept
        if not (has_id(e) and e.get("source") == "subagent_transcript")
        or latest[e["agent_id"]][1] == i
    ]


def _classify_dispatch(entry, role_durations):
    """Return "stalled", "aborted", or "normal" for one raw dispatch-usage
    log entry. `role_durations` is the list of every raw duration_ms this
    session recorded for the same role (including `entry` itself), used to
    compute that role's own median for stall detection -- a role's outlier
    threshold is relative to its own typical duration, not a global one,
    since roles genuinely differ in how long a normal dispatch takes.
    """
    dur = entry.get("duration_ms") or 0
    median = _percentile(role_durations, 50) if role_durations else 0
    if median and dur > max(STALL_DURATION_MULTIPLE * median, 1):
        return "stalled"
    usage = entry.get("usage") or {}
    output = usage.get("output_tokens")
    if dur < ABORT_DURATION_MS and (output is None or output < ABORT_OUTPUT_TOKENS):
        return "aborted"
    return "normal"


def _tokens(text):
    return set(_TOKEN_RE.findall((text or "").lower()))


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _percentile(values, pct):
    """Nearest-rank percentile over a list of numbers (0 < pct <= 100).

    Pure stdlib, no interpolation -- good enough for the small n (tens to
    low hundreds of dispatches) this script ever sees, and simpler than
    pulling in statistics.quantiles for a one-line need.
    """
    if not values:
        return 0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[idx]


def stats_log(memory_root, since=None, since_text=""):
    log_path = os.path.join(memory_root, LOG_FILENAME)
    if not os.path.isfile(log_path):
        print(f"No {LOG_FILENAME} found at {memory_root} -- no searches run yet this checkout.")
        return 0

    entries = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    if not entries:
        print("Log file exists but has no parseable entries.")
        return 0

    entries = _apply_since(entries, since, "search-log")
    if not entries:
        print(_empty_window_message("search-log", since_text))
        return 0

    total = len(entries)
    with_hits = sum(1 for e in entries if e.get("hit_count", 0) > 0)
    by_role = Counter(e.get("role", "unknown") for e in entries)
    hit_ids = Counter(
        hit_id for e in entries for hit_id in e.get("top_hit_ids", [])
    )

    print(f"Queries run:      {total}")
    print(f"Queries with hits: {with_hits} ({100 * with_hits / total:.0f}%)")
    print(f"Queries with zero hits: {total - with_hits}")
    print()
    print("By role:")
    for role, count in by_role.most_common():
        print(f"  {role:<20} {count}")
    if hit_ids:
        print()
        print("Most-surfaced entry ids (top 3 of each query):")
        for entry_id, count in hit_ids.most_common(10):
            print(f"  {count:3d}  {entry_id}")

    scored = [e["top_score"] for e in entries if isinstance(e.get("top_score"), (int, float))]
    if scored:
        print()
        print(
            f"Top-hit BM25 score distribution ({len(scored)} of {total} queries logged "
            "with a score -- older log lines predate this field):"
        )
        print(
            f"  min={min(scored):.3f}  p50={_percentile(scored, 50):.3f}  "
            f"p90={_percentile(scored, 90):.3f}  max={max(scored):.3f}"
        )
        print(
            "  Today's 'hit' bar is any score > 0 -- deliberately low. Use this "
            "distribution to judge whether a stricter, calibrated threshold would "
            "still catch real hits before tightening it."
        )

    print()
    print("Query diversity (advisory only -- see search-count guidance in")
    print("CLAUDE.md/agent files; this flags the two mechanically-detectable")
    print("failure shapes, not query quality in general):")
    by_role_entries = {}
    for e in entries:
        by_role_entries.setdefault(e.get("role", "unknown"), []).append(e.get("query", ""))
    any_flag = False
    for role, queries in by_role_entries.items():
        if len(queries) == 1:
            print(f"  {role}: only 1 query logged -- never trust a single query alone.")
            any_flag = True
            continue
        tokenized = [_tokens(q) for q in queries]
        for i in range(len(queries)):
            for j in range(i + 1, len(queries)):
                sim = _jaccard(tokenized[i], tokenized[j])
                if sim >= DUPLICATE_QUERY_JACCARD_THRESHOLD:
                    print(
                        f"  {role}: near-duplicate queries (word-overlap {sim:.0%}) -- "
                        f"{queries[i]!r} / {queries[j]!r}"
                    )
                    any_flag = True
    if not any_flag:
        print("  Nothing flagged.")
    print()
    print("Copy `Queries run` and `Queries with hits` into this task's episodic")
    print("entry as memory_queries_run / memory_queries_with_hits before writing it.")
    return 0


def _entry_id(path, fm):
    return fm.get("id") or os.path.basename(path)


def _duplicate_role_figures(episodic):
    """Return {(entry id, role)} for every role whose (count, total_tokens>0)
    repeats an earlier entry's figures for that role, "earlier" by `created`."""
    groups = {}
    for path, fm in episodic:
        try:
            du = json.loads(fm.get("dispatch_usage") or "{}")
        except (json.JSONDecodeError, TypeError):
            continue
        for role, stats in du.items():
            count = int(stats.get("count") or 0)
            tokens = int(stats.get("total_tokens") or 0)
            if tokens > 0:
                groups.setdefault((role, count, tokens), []).append(
                    (str(fm.get("created") or ""), _entry_id(path, fm))
                )
    duplicates = set()
    for (role, _count, _tokens), members in groups.items():
        for _created, entry_id in sorted(members)[1:]:
            duplicates.add((entry_id, role))
    return duplicates


def stats_rollup(memory_root):
    total_queries = 0
    total_with_hits = 0
    tasks_with_data = 0
    used_entry_counts = Counter()
    total_orchestrator_tokens = 0
    entries_with_orchestrator_tokens = 0
    total_orchestrator_usage = 0
    entries_with_orchestrator_usage = 0

    # role -> {"count", "total_tokens", "total_duration_ms", "usage": {...},
    #          "max_duration_ms", "by_model": Counter}
    dispatch_totals = {}
    # one row per episodic entry that carries dispatch_usage, for the
    # time-ordered trend view below.
    dispatch_timeline = []
    # (entry_id, elapsed_minutes) for every entry with a parseable
    # slice_started_at/created pair -- wall-clock time per slice.
    wall_clock_entries = []
    # (role, count, total_tokens) -> entry ids, to flag pasted-copy double counts.
    identical_figures = {}
    episodic = [(path, fm) for path, entry_type, fm, _body in _common.iter_entries(memory_root) if entry_type == "episodic"]
    # (entry id, role) pairs whose figures repeat an earlier entry's; left out of the totals.
    duplicate_roles = _duplicate_role_figures(episodic)

    for path, fm in episodic:
        q = fm.get("memory_queries_run")
        h = fm.get("memory_queries_with_hits")
        if q is not None or h is not None:
            tasks_with_data += 1
            total_queries += int(q or 0)
            total_with_hits += int(h or 0)
            for entry_id in fm.get("memory_entries_used") or []:
                used_entry_counts[entry_id] += 1

        otd = fm.get("orchestrator_tokens_delta")
        if otd is not None:
            entries_with_orchestrator_tokens += 1
            total_orchestrator_tokens += int(otd or 0)

        out = fm.get("orchestrator_usage_tokens")
        if out is not None:
            entries_with_orchestrator_usage += 1
            total_orchestrator_usage += int(out or 0)

        started = _parse_iso(fm.get("slice_started_at"))
        finished = _parse_iso(fm.get("created"))
        if started and finished:
            elapsed_minutes = (finished - started).total_seconds() / 60
            if elapsed_minutes >= 0:
                wall_clock_entries.append((fm.get("id") or os.path.basename(path), elapsed_minutes))

        du_raw = fm.get("dispatch_usage")
        if du_raw:
            try:
                du = json.loads(du_raw)
            except (json.JSONDecodeError, TypeError):
                continue
            row = {"id": _entry_id(path, fm), "created": fm.get("created") or "", "by_role": {}}
            for role, stats in du.items():
                count = int(stats.get("count") or 0)
                tokens = int(stats.get("total_tokens") or 0)
                if tokens > 0:
                    identical_figures.setdefault((role, count, tokens), []).append(row["id"])
                if (row["id"], role) in duplicate_roles:
                    continue
                # normal_count/excluded are absent on entries written before
                # 2026-09-27's trimming feature -- treat that as "no
                # exclusions recorded," i.e. every dispatch counts toward
                # duration, same as this script's old, untrimmed behavior.
                normal_count = int(stats.get("normal_count") if stats.get("normal_count") is not None else count)
                tokens_excl_aborted = int(
                    stats.get("total_tokens_excluding_aborted")
                    if stats.get("total_tokens_excluding_aborted") is not None else tokens
                )
                excluded = stats.get("excluded") or {}
                dur = int(stats.get("total_duration_ms") or 0)
                usage = stats.get("usage") or {}
                entry_max = int(stats.get("max_duration_ms") or 0)
                if role not in dispatch_totals:
                    dispatch_totals[role] = {
                        "count": 0, "total_tokens": 0, "total_tokens_excluding_aborted": 0,
                        "normal_count": 0, "total_duration_ms": 0,
                        "excluded": Counter(),
                        "usage": {
                            "input_tokens": 0, "output_tokens": 0,
                            "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
                        },
                        "max_duration_ms": 0,
                        "by_model": Counter(),
                        "sources": Counter(),
                    }
                dispatch_totals[role]["count"] += count
                dispatch_totals[role]["total_tokens"] += tokens
                dispatch_totals[role]["total_tokens_excluding_aborted"] += tokens_excl_aborted
                dispatch_totals[role]["normal_count"] += normal_count
                dispatch_totals[role]["total_duration_ms"] += dur
                for kind in ("stalled", "aborted"):
                    dispatch_totals[role]["excluded"][kind] += int(excluded.get(kind) or 0)
                for key in dispatch_totals[role]["usage"]:
                    dispatch_totals[role]["usage"][key] += int(usage.get(key) or 0)
                dispatch_totals[role]["max_duration_ms"] = max(
                    dispatch_totals[role]["max_duration_ms"], entry_max
                )
                for model, mcount in (stats.get("by_model") or {}).items():
                    dispatch_totals[role]["by_model"][model] += int(mcount or 0)
                for source, scount in (stats.get("sources") or {}).items():
                    dispatch_totals[role]["sources"][source] += int(scount or 0)
                row["by_role"][role] = {
                    "count": count,
                    "avg_tokens": round(tokens / count) if count else 0,
                    "avg_duration_ms": round(dur / normal_count) if normal_count else 0,
                    "p50_duration_ms": stats.get("p50_duration_ms"),
                    "p90_duration_ms": stats.get("p90_duration_ms"),
                    "max_duration_ms": stats.get("max_duration_ms"),
                }
            dispatch_timeline.append(row)

    for (role, count, tokens), ids in sorted(identical_figures.items()):
        if len(ids) > 1:
            print(
                f"WARNING: role {role} has identical figures (count={count}, total_tokens={tokens}) "
                f"in {len(ids)} entries: {', '.join(sorted(ids))} -- likely a copied dispatch_usage; "
                "all but the earliest entry (by created) were excluded from the totals below.",
                file=sys.stderr,
            )

    print(f"Episodic entries with recorded memory stats: {tasks_with_data}")
    if tasks_with_data == 0:
        print(
            "None yet -- these fields are optional and only populated once an "
            "orchestrator starts filling them in at step 6."
        )
    else:
        print(f"Total queries run (across all recorded tasks): {total_queries}")
        if total_queries:
            print(
                f"Total queries with hits: {total_with_hits} "
                f"({100 * total_with_hits / total_queries:.0f}%)"
            )
        if used_entry_counts:
            print()
            print("Entries most often self-reported as actually used:")
            for entry_id, count in used_entry_counts.most_common(15):
                print(f"  {count:3d}  {entry_id}")

    print()
    print(f"Episodic entries with recorded orchestrator token delta: {entries_with_orchestrator_tokens}")
    if entries_with_orchestrator_tokens:
        print(
            f"Total orchestrator overhead (sum of per-slice tokens-left deltas): "
            f"{total_orchestrator_tokens:,}"
        )
        print(
            "  (directional only -- see stats.py's own docstring on what this counter "
            "does and doesn't measure. This is the orchestrator's own overhead, separate "
            "from and additional to the subagent dispatch totals below.)"
        )
    else:
        print(
            "None yet -- optional, filled in by noting the transcript's own "
            "`<total_tokens>N tokens left</total_tokens>` reading at a slice's start and "
            "end and recording the delta as `orchestrator_tokens_delta` frontmatter."
        )
    if entries_with_orchestrator_usage:
        print(
            f"Orchestrator usage tokens (transcript total, incl. cache reads): "
            f"{total_orchestrator_usage:,} across {entries_with_orchestrator_usage} entries"
        )

    print()
    print(f"Episodic entries with recorded wall-clock time: {len(wall_clock_entries)}")
    if wall_clock_entries:
        minutes = [m for _id, m in wall_clock_entries]
        avg_minutes = sum(minutes) / len(minutes)
        print(
            f"Wall-clock time per slice (dispatch start to episodic-entry write): "
            f"avg={avg_minutes:.0f}min  p50={_percentile(minutes, 50):.0f}min  "
            f"p90={_percentile(minutes, 90):.0f}min  max={max(minutes):.0f}min"
        )
        print(
            "  (velocity, not cost -- distinct from the token/duration numbers above. "
            "Measures dispatch-start to episodic-entry-write, which undercounts a slice "
            "that also waited on human review/merge after that point.)"
        )
    else:
        print(
            "None yet -- optional, filled in by recording the current time as "
            "`slice_started_at` frontmatter when a slice's first dispatch goes out; "
            "rollup computes the elapsed time against the entry's own `created` field, "
            "no delta math needed from the orchestrator."
        )

    print()
    print(f"Episodic entries with recorded dispatch usage: {len(dispatch_timeline)}")
    if not dispatch_timeline:
        print(
            "None yet -- `dispatch_usage` is optional and only populated once an "
            "orchestrator starts filling it in at step 6 (see "
            "`dispatch-summary` mode)."
        )
        return 0

    print()
    print("Cumulative per-role totals (all recorded tasks):")
    grand_total_tokens = 0
    grand_total_tokens_excl_aborted = 0
    grand_total_count = 0
    for role, t in sorted(dispatch_totals.items(), key=lambda kv: -kv[1]["count"]):
        avg_tokens = round(t["total_tokens"] / t["count"]) if t["count"] else 0
        avg_duration = round(t["total_duration_ms"] / t["normal_count"]) if t["normal_count"] else 0
        models = ", ".join(f"{m}:{c}" for m, c in t["by_model"].most_common())
        grand_total_tokens += t["total_tokens"]
        grand_total_tokens_excl_aborted += t["total_tokens_excluding_aborted"]
        grand_total_count += t["count"]
        print(
            f"  {role:<20} count={t['count']:<4} total_tokens={t['total_tokens']:>12,} "
            f"avg_tokens={avg_tokens:<8} avg_duration_ms(trimmed)={avg_duration:<8} "
            f"max_duration_ms(trimmed)={t['max_duration_ms']:<8} models=[{models}]"
        )
        stalled, aborted = t["excluded"].get("stalled", 0), t["excluded"].get("aborted", 0)
        if stalled or aborted:
            print(
                f"      excluded from duration stats: {stalled} stalled, {aborted} aborted "
                f"(of {t['count']} total dispatches) -- see stats.py's own docstring for what "
                "these mean"
            )
            if aborted:
                print(
                    f"      total_tokens_excluding_aborted={t['total_tokens_excluding_aborted']:,} "
                    f"(vs. raw total_tokens={t['total_tokens']:,})"
                )
        tr = t["sources"].get("subagent_transcript", 0)
        fg = t["sources"].get("posttooluse_foreground", 0)
        bg = t["sources"].get("orchestrator_notification", 0)
        unknown_source = t["count"] - tr - fg - bg
        if tr or fg or bg:
            print(
                f"      coverage: {tr} transcript, {fg} foreground (real usage breakdown), "
                f"{bg} background (coarse total only)"
                + (f", {unknown_source} pre-dating source tracking" if unknown_source > 0 else "")
            )
        else:
            print(
                "      coverage: unknown -- every dispatch here was recorded before "
                "per-role source tracking existed (pre-2026-09-27); its total_tokens "
                "is real but there's no record of foreground/background split."
            )
        u = t["usage"]
        if any(u.values()):
            cache_share = (
                100 * u["cache_read_input_tokens"] / (u["input_tokens"] + u["cache_read_input_tokens"])
                if (u["input_tokens"] + u["cache_read_input_tokens"]) else 0
            )
            print(
                f"      input={u['input_tokens']} output={u['output_tokens']} "
                f"cache_creation={u['cache_creation_input_tokens']} "
                f"cache_read={u['cache_read_input_tokens']} (cache-read share of input: {cache_share:.0f}%)"
            )
    print(
        "  (max_duration_ms/avg_duration_ms above are TRIMMED -- they exclude stalled and "
        "aborted dispatches, see this script's own docstring; p50/p90 are NOT summed here -- "
        "see the per-entry trend below for each task's own p50/p90, since percentiles of "
        "percentiles aren't mathematically valid to average.)"
    )
    print(
        f"  TOTAL across all roles: {grand_total_count} dispatches, "
        f"{grand_total_tokens:,} tokens ({grand_total_tokens_excl_aborted:,} excluding aborted "
        "dispatches). This is subagent dispatch spend only -- add the orchestrator overhead "
        "total above for the full picture, and see this script's own docstring before "
        "converting either into a dollar estimate (no pricing table is hardcoded here on "
        "purpose, since it goes stale -- look up current per-model rates before quoting a cost)."
    )

    print()
    print("Derived stats:")
    num_slices = len(dispatch_timeline)
    if num_slices:
        tokens_per_slice = round(grand_total_tokens / num_slices)
        tokens_per_slice_excl_aborted = round(grand_total_tokens_excl_aborted / num_slices)
        print(
            f"  Tokens per shipped slice: {tokens_per_slice:,} raw / "
            f"{tokens_per_slice_excl_aborted:,} excluding aborted dispatches, across "
            f"{num_slices} slices. (Proxy: one episodic entry with dispatch_usage == one "
            "shipped slice, per this project's own convention of writing that entry at "
            "step 6 after reviewer APPROVE + merge -- not independently verified against "
            "merged-PR count.)"
        )
    reviewed = [row for row in dispatch_timeline if "reviewer" in row["by_role"]]
    first_round = [row for row in reviewed if row["by_role"]["reviewer"]["count"] == 1]
    if reviewed:
        rate = 100 * len(first_round) / len(reviewed)
        print(
            f"  First-round APPROVE rate: {len(first_round)}/{len(reviewed)} ({rate:.0f}%). "
            "(Proxy: reviewer dispatched exactly once for that slice -- a slice can dispatch "
            "reviewer more than once for a reason other than a REQUEST CHANGES round, e.g. "
            "re-verifying after a rebase, so this slightly undercounts the true first-round "
            "rate; treat as directional.)"
        )
    escalation_lines = []
    for role, indicator in ROLE_ESCALATION_INDICATOR.items():
        t = dispatch_totals.get(role)
        if not t:
            continue
        tracked_total = sum(t["by_model"].values())
        if not tracked_total:
            continue
        escalated = sum(c for m, c in t["by_model"].items() if indicator in m.lower())
        escalation_lines.append(
            f"  {role}: {escalated}/{tracked_total} dispatches escalated to a model "
            f"containing '{indicator}' ({100 * escalated / tracked_total:.0f}%)"
        )
    if escalation_lines:
        print("  Model escalation frequency (of dispatches with a recorded model):")
        for line in escalation_lines:
            print(line)
        print(
            "    (See the dev-workflow-loop skill's 'Model notes' section for when an "
            "escalation is supposed to trigger -- two consecutive rounds of a genuine "
            "functional regression in that role's own output. A high rate here is a signal "
            "worth investigating, not necessarily a problem on its own.)"
        )

    print()
    print("Per-entry trend (oldest first -- watch avg_duration_ms/p90 move after a workflow change):")
    for row in sorted(dispatch_timeline, key=lambda r: r["created"]):
        role_bits = ", ".join(
            f"{role}: {s['count']}x avg {s['avg_duration_ms']}ms/{s['avg_tokens']}tok "
            f"(p50/p90/max={s.get('p50_duration_ms')}/{s.get('p90_duration_ms')}/{s.get('max_duration_ms')})"
            for role, s in row["by_role"].items()
        )
        print(f"  {row['created']}  {row['id']}")
        print(f"      {role_bits}")
    return 0


def _print_dispatch_log_section(log_path):
    """Print the role/usage summary of .dispatch_log.jsonl; False when it has nothing to show."""
    entries = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    if not entries:
        print("Log file exists but has no parseable entries.")
        return False

    by_role = Counter(e.get("role", "unknown") for e in entries)
    with_usage = [
        e for e in entries
        if (e.get("usage") or {}).get("total_tokens") is not None
        or (e.get("usage") or {}).get("input_tokens") is not None
    ]

    print(f"Dispatches logged: {len(entries)}")
    print()
    print("By role:")
    for role, count in by_role.most_common():
        print(f"  {role:<20} {count}")
    print()
    if with_usage:
        total_in = sum((e["usage"].get("input_tokens") or 0) for e in with_usage)
        total_out = sum((e["usage"].get("output_tokens") or 0) for e in with_usage)
        print(f"Dispatches with usage numbers present: {len(with_usage)} of {len(entries)}")
        print(f"  total input tokens:  {total_in}")
        print(f"  total output tokens: {total_out}")
        with_cache = [
            e for e in with_usage
            if (e["usage"].get("cache_read_input_tokens") is not None
                or e["usage"].get("cache_creation_input_tokens") is not None)
        ]
        if with_cache:
            total_cache_read = sum((e["usage"].get("cache_read_input_tokens") or 0) for e in with_cache)
            total_cache_creation = sum((e["usage"].get("cache_creation_input_tokens") or 0) for e in with_cache)
            print(f"  total cache-read input tokens:     {total_cache_read}")
            print(f"  total cache-creation input tokens: {total_cache_creation}")
            if total_in:
                print(
                    f"  cache-read share of input: "
                    f"{100 * total_cache_read / (total_in + total_cache_read):.0f}% "
                    "(higher = the 'point at artifacts by path' convention is actually paying off)"
                )
    else:
        print(
            "No dispatch in this log carries a usage/token field -- confirmed as of "
            "2026-08-31 that Claude Code's SubagentStop payload never includes usage "
            "numbers in this environment (see log-dispatch-usage.sh's own docstring). "
            "This log still records role + raw payload per dispatch either way. Real "
            "usage numbers, where available, live in a separate file -- see below."
        )
    return True


def stats_dispatch(memory_root):
    log_path = os.path.join(memory_root, DISPATCH_LOG_FILENAME)
    usage_log_path = os.path.join(memory_root, DISPATCH_USAGE_LOG_FILENAME)
    if os.path.isfile(log_path):
        if not _print_dispatch_log_section(log_path):
            return 0
    elif os.path.isfile(usage_log_path):
        print(f"No {DISPATCH_LOG_FILENAME} found at {memory_root}; usage log only.")
    else:
        print(f"No {DISPATCH_LOG_FILENAME} found at {memory_root} -- no dispatches logged yet this checkout.")
        return 0

    print()
    if not os.path.isfile(usage_log_path):
        print(
            f"No {DISPATCH_USAGE_LOG_FILENAME} found -- no dispatch usage numbers logged "
            "yet this checkout (see log-dispatch-usage-foreground.sh and "
            "log-background-dispatch-usage.sh)."
        )
        return 0

    usage_entries = []
    with open(usage_log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                usage_entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    if not usage_entries:
        print(f"{DISPATCH_USAGE_LOG_FILENAME} exists but has no parseable entries.")
        return 0

    usage_entries = _dedupe_by_agent(usage_entries)
    by_source = Counter(e.get("source", "unknown") for e in usage_entries)
    by_usage_role = Counter(e.get("role", "unknown") for e in usage_entries)
    by_model = Counter(e.get("model", "unknown") for e in usage_entries)
    total_tokens = sum((e.get("total_tokens") or 0) for e in usage_entries)

    print(f"Dispatch usage entries logged: {len(usage_entries)}")
    print(f"  total tokens (sum of totals, all sources): {total_tokens}")
    print()
    print("By source:")
    for source, count in by_source.most_common():
        label = {
            "subagent_transcript": "subagent transcript, read at completion (full input/output/cache breakdown)",
            "posttooluse_foreground": "foreground dispatch, hook-captured (full input/output/cache breakdown)",
            "orchestrator_notification": "background dispatch, orchestrator-logged best-effort (total only, no breakdown)",
        }.get(source, source)
        print(f"  {source:<24} {count:<4} -- {label}")
    print()
    print("By role:")
    for role, count in by_usage_role.most_common():
        print(f"  {role:<20} {count}")
    print()
    print("By model (background entries only carry this when the orchestrator")
    print("passed one -- \"unknown\" for older log lines predating model attribution):")
    for model, count in by_model.most_common():
        print(f"  {model:<20} {count}")

    durations = [e["duration_ms"] for e in usage_entries if isinstance(e.get("duration_ms"), (int, float))]
    if durations:
        p50 = _percentile(durations, 50)
        p90 = _percentile(durations, 90)
        dmax = max(durations)
        print()
        print(f"Duration across all {len(durations)} dispatches with a duration: "
              f"p50={p50:.0f}ms  p90={p90:.0f}ms  max={dmax:.0f}ms")
        outlier_threshold = max(3 * p50, 1)
        outliers = [e for e in usage_entries if (e.get("duration_ms") or 0) > outlier_threshold]
        if outliers:
            print(
                f"  WARNING: {len(outliers)} dispatch(es) ran >3x the p50 duration -- this is "
                "exactly the shape a silent permission-prompt stall produces (a real incident "
                "here inflated an average ~4x before being caught by hand). Check these before "
                "trusting an average that includes them:"
            )
            for e in sorted(outliers, key=lambda x: -(x.get("duration_ms") or 0))[:5]:
                print(
                    f"    {e.get('duration_ms')}ms  role={e.get('role', 'unknown')}  "
                    f"agent_id={e.get('agent_id', 'unknown')}  ts={e.get('ts', 'unknown')}"
                )

        aborted = [
            e for e in usage_entries
            if (e.get("duration_ms") or 0) < ABORT_DURATION_MS
            and ((e.get("usage") or {}).get("output_tokens") is None
                 or (e.get("usage") or {}).get("output_tokens") < ABORT_OUTPUT_TOKENS)
        ]
        if aborted:
            print(
                f"  NOTE: {len(aborted)} dispatch(es) ran under {ABORT_DURATION_MS // 1000}s with "
                f"under {ABORT_OUTPUT_TOKENS} output tokens -- likely a context-load-then-kill/"
                "restart, not real completed work. `dispatch-summary`/`rollup` exclude these from "
                "duration and from `total_tokens_excluding_aborted`; they still count in this "
                "mode's raw totals above:"
            )
            for e in sorted(aborted, key=lambda x: x.get("duration_ms") or 0)[:5]:
                print(
                    f"    {e.get('duration_ms')}ms  role={e.get('role', 'unknown')}  "
                    f"agent_id={e.get('agent_id', 'unknown')}  ts={e.get('ts', 'unknown')}"
                )

    rich = [e for e in usage_entries if e.get("source") in BREAKDOWN_SOURCES]
    if rich:
        total_in = sum((e["usage"].get("input_tokens") or 0) for e in rich)
        total_out = sum((e["usage"].get("output_tokens") or 0) for e in rich)
        total_cache_read = sum((e["usage"].get("cache_read_input_tokens") or 0) for e in rich)
        total_cache_creation = sum((e["usage"].get("cache_creation_input_tokens") or 0) for e in rich)
        print()
        print(f"Transcript and foreground breakdown ({len(rich)} entries with real input/output/cache data):")
        print(f"  total input tokens:  {total_in}")
        print(f"  total output tokens: {total_out}")
        print(f"  total cache-read input tokens:     {total_cache_read}")
        print(f"  total cache-creation input tokens: {total_cache_creation}")
        if total_in or total_cache_read:
            print(
                f"  cache-read share of input: "
                f"{100 * total_cache_read / (total_in + total_cache_read):.0f}% "
                "(higher = the 'point at artifacts by path' convention is actually paying off)"
            )

    background_count = by_source.get("orchestrator_notification", 0)
    if background_count:
        print()
        print(
            f"Note: {background_count} background-dispatch entr{'y' if background_count == 1 else 'ies'} "
            f"{'is' if background_count == 1 else 'are'} orchestrator-logged best-effort and "
            f"{'carries' if background_count == 1 else 'carry'} no input/output/cache breakdown -- "
            "this is a real Claude Code environment gap (no hook fires with usage data at "
            "async completion), not a bug in this script. Some background dispatches may be "
            "missing entirely if the orchestrator didn't log them -- that's an accepted gap, "
            "not something to chase down."
        )
    return 0


def stats_dispatch_summary(memory_root, since=None, since_text=""):
    """Summarize THIS session's .dispatch_usage_log.jsonl into a per-role
    shape, and print it as a ready-to-paste `dispatch_usage` frontmatter
    line for a new episodic entry. Run this right before writing that
    entry at step 6 -- same convention as `log` mode for
    memory_queries_run/with_hits.

    Deliberately built only from .dispatch_usage_log.jsonl, not
    .dispatch_log.jsonl: the latter has no duration/token data at all (see
    `dispatch` mode), so merging it in would only add zero-value noise.
    This means the count here reflects dispatches that got a usage entry
    (every foreground one, plus whichever background ones the orchestrator
    remembered to log) -- not literally every dispatch this session ran.

    Per role, the persisted shape is:
        {count, total_tokens, total_tokens_excluding_aborted,
         total_duration_ms, normal_count, excluded: {stalled, aborted},
         p50_duration_ms, p90_duration_ms, max_duration_ms,
         usage: {input_tokens, output_tokens,
                 cache_creation_input_tokens, cache_read_input_tokens},
         by_model: {model: count},
         sources: {subagent_transcript: count, posttooluse_foreground: count,
                   orchestrator_notification: count}}
    `count`/`total_tokens`/`usage`/`by_model`/`sources` cover EVERY
    dispatch, unfiltered -- real cost was incurred regardless of outcome.
    `total_duration_ms`/`normal_count`/`p50`/`p90`/`max_duration_ms` are
    TRIMMED -- they exclude "stalled" (>3x this role's own median
    duration, the shape a silent permission-prompt stall produces) and
    "aborted" (<15s AND <50 output tokens, the shape of a dispatch that
    loaded context and got killed before doing real work) dispatches, per
    the module docstring's own section on this. `excluded` says how many
    of each. `total_tokens_excluding_aborted` is `total_tokens` minus only
    the "aborted" dispatches' tokens (stalled ones did real work
    eventually, so their tokens stay counted even where their duration
    doesn't) -- use it for "cost per completed unit of work," and
    `total_tokens` for "what did this actually cost."
    `usage` sub-fields are 0 for a role whose dispatches were all
    background (no breakdown available there -- see
    log-background-dispatch-usage.sh). `sources` says exactly how many of
    this role's dispatches were foreground (real usage breakdown) vs.
    background (coarse total only) -- read it before trusting a role's
    `usage` numbers as representative of its actual token mix, and prefer
    `run_in_background: false` for a loop step whose result blocks the very
    next action anyway (the common case for this framework's sequential
    architect->test-writer->implementer->reviewer steps) specifically to
    grow the foreground share over time; reserve background for genuine,
    deliberate parallelism. `p50`/`p90`/`max` are this session's own
    numbers, not a true cross-session percentile -- `rollup` can only take
    the max of these (a real global max) and the per-entry trend, not
    recompute an exact percentile across entries it never saw the raw
    durations for.
    """
    usage_log_path = os.path.join(memory_root, DISPATCH_USAGE_LOG_FILENAME)
    if not os.path.isfile(usage_log_path):
        print(f"No {DISPATCH_USAGE_LOG_FILENAME} found -- nothing to summarize this checkout.")
        return 0

    entries = []
    with open(usage_log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    if not entries:
        print(f"{DISPATCH_USAGE_LOG_FILENAME} exists but has no parseable entries.")
        return 0

    entries = _apply_since(entries, since, "dispatch-usage")
    if not entries:
        print(_empty_window_message("dispatch-usage", since_text))
        return 0
    entries = _dedupe_by_agent(entries)

    # Pass 1: raw per-role durations, needed to compute each role's own
    # median before we can classify any individual dispatch against it.
    raw_durations_by_role = {}
    for e in entries:
        raw_durations_by_role.setdefault(e.get("role", "unknown"), []).append(e.get("duration_ms") or 0)

    by_role_models = {}
    by_role_sources = {}
    by_role_normal_durations = {}
    by_role = {}
    for e in entries:
        role = e.get("role", "unknown")
        tokens = e.get("total_tokens") or 0
        dur = e.get("duration_ms") or 0
        usage = e.get("usage") or {}
        kind = _classify_dispatch(e, raw_durations_by_role.get(role) or [])
        r = by_role.setdefault(role, {
            "count": 0, "total_tokens": 0, "total_tokens_excluding_aborted": 0,
            "total_duration_ms": 0,
            "usage": {
                "input_tokens": 0, "output_tokens": 0,
                "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
            },
            "excluded": {"stalled": 0, "aborted": 0},
        })
        r["count"] += 1
        r["total_tokens"] += tokens
        if kind != "aborted":
            r["total_tokens_excluding_aborted"] += tokens
        for key in r["usage"]:
            r["usage"][key] += usage.get(key) or 0
        by_role_models.setdefault(role, Counter())[e.get("model", "unknown")] += 1
        by_role_sources.setdefault(role, Counter())[e.get("source", "unknown")] += 1
        if kind == "normal":
            r["total_duration_ms"] += dur
            by_role_normal_durations.setdefault(role, []).append(dur)
        else:
            r["excluded"][kind] += 1

    for role, r in by_role.items():
        durations = by_role_normal_durations.get(role) or []
        r["normal_count"] = len(durations)
        r["p50_duration_ms"] = round(_percentile(durations, 50)) if durations else 0
        r["p90_duration_ms"] = round(_percentile(durations, 90)) if durations else 0
        r["max_duration_ms"] = max(durations) if durations else 0
        r["by_model"] = dict(by_role_models[role])
        r["sources"] = dict(by_role_sources[role])

    print(f"This session's dispatch usage ({len(entries)} entries, by role):")
    for role, r in sorted(by_role.items(), key=lambda kv: -kv[1]["count"]):
        avg_tokens = round(r["total_tokens"] / r["count"]) if r["count"] else 0
        avg_duration = round(r["total_duration_ms"] / r["normal_count"]) if r["normal_count"] else 0
        models = ", ".join(f"{m}:{c}" for m, c in r["by_model"].items())
        tr = r["sources"].get("subagent_transcript", 0)
        fg = r["sources"].get("posttooluse_foreground", 0)
        bg = r["sources"].get("orchestrator_notification", 0)
        print(
            f"  {role:<20} count={r['count']:<4} "
            f"avg_tokens={avg_tokens:<8} avg_duration_ms(trimmed)={avg_duration:<8} "
            f"p50/p90/max_ms(trimmed)={r['p50_duration_ms']}/{r['p90_duration_ms']}/{r['max_duration_ms']} "
            f"models=[{models}]"
        )
        print(
            f"    coverage: {tr} transcript, {fg} foreground (real input/output/cache usage), "
            f"{bg} background (coarse total only)"
        )
        stalled, aborted = r["excluded"]["stalled"], r["excluded"]["aborted"]
        if stalled or aborted:
            print(
                f"    excluded from duration stats: {stalled} stalled (>3x this role's own "
                f"median -- likely a permission-prompt wait), {aborted} aborted (<15s, <50 "
                "output tokens -- likely a context-load-then-kill, no real work done)"
            )
            if aborted:
                print(
                    f"    total_tokens_excluding_aborted={r['total_tokens_excluding_aborted']} "
                    f"(vs. raw total_tokens={r['total_tokens']} -- the difference is tokens "
                    "spent on dispatches that never produced real work)"
                )

    print()
    print("Paste this into the new episodic entry's frontmatter (as one line):")
    print(f"dispatch_usage: '{json.dumps(by_role, separators=(',', ':'))}'")
    print()
    print(
        "Omit this field entirely if this task's dispatches aren't worth "
        "recording (e.g. pure diagnostic/probe work, not real task progress)."
    )
    return 0


def main():
    args = sys.argv[1:]
    if len(args) < 2 or args[1] not in ("log", "rollup", "dispatch", "dispatch-summary"):
        print(__doc__)
        return 1
    memory_root, mode, rest = args[0], args[1], args[2:]
    since, since_text = None, ""
    if rest:
        if rest[0] != "--since" or len(rest) > 2:
            print(__doc__)
            return 1
        if mode not in ("log", "dispatch-summary"):
            print(f"error: --since is only supported on log and dispatch-summary, not {mode}", file=sys.stderr)
            return 1
        if len(rest) == 1:
            print("error: --since needs a value (an ISO-8601 timestamp)", file=sys.stderr)
            return 1
        since_text = rest[1]
        since = _parse_since(since_text)
        if since is None:
            print(f"error: --since value {since_text!r} is not an ISO-8601 timestamp", file=sys.stderr)
            return 1
    if not os.path.isdir(memory_root):
        print(f"error: {memory_root} is not a directory")
        return 1
    if mode == "log":
        return stats_log(memory_root, since, since_text)
    if mode == "dispatch":
        return stats_dispatch(memory_root)
    if mode == "dispatch-summary":
        return stats_dispatch_summary(memory_root, since, since_text)
    return stats_rollup(memory_root)


if __name__ == "__main__":
    sys.exit(main())
