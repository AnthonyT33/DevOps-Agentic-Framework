---
id: ep-YYYYMMDD-short-slug
type: episodic
title: "Short human-readable title of what happened"
created: YYYY-MM-DDTHH:MM:SSZ
source: "session id, PR link, or agent/human name"
entities: [entity-id-1, entity-id-2]
tags: [tag1, tag2]
event_type: action
outcome: success
confidence: medium
# Optional unless the memory root's config.json declares `require_slice_stats`
# (then required of matching slice entries, together with dispatch_usage
# below, or else a non-empty stats_unavailable). Fill in from
# `python stats.py <memory_root> log --since <slice_started_at>` right before
# writing this entry, plus what subagents self-reported as actually used
# (distinct from entries a search merely surfaced). Omit all three if this
# task ran no memory searches worth recording. See stats.py's own docstring.
# memory_queries_run: 6
# memory_queries_with_hits: 4
# memory_entries_used: [proc-YYYYMMDD-some-entry]
# Optional unless `require_slice_stats` applies (see above) -- fill in from
# `python stats.py <memory_root> dispatch-summary --since <slice_started_at>`
# right before writing this entry (it prints this exact line, ready to
# paste). A JSON-encoded string, not a nested map -- this format's
# frontmatter is deliberately flat (see _common.py's docstring), so
# per-role usage is packed into one scalar value instead. `stats.py rollup`
# parses it back out across every episodic entry for a durable, cross-
# session, per-role trend view (token/duration averages over time -- the
# thing to watch after a workflow change to see if agents actually got
# faster). Omit entirely if this task's dispatches aren't worth recording
# (e.g. pure diagnostic/probe work, not real task progress). Per role:
# input/output/cache-creation/cache-read token totals, a per-model
# dispatch count, a foreground/background `sources` split (real usage
# breakdown vs. coarse total only -- see the Token accounting doc for why
# only foreground dispatches carry the input/output/cache breakdown at
# all), and p50/p90/max duration. As of 2026-09-27 the duration figures
# (total_duration_ms/p50/p90/max/normal_count) are TRIMMED -- they exclude
# "stalled" (>3x this role's own median, e.g. a silent permission-prompt
# wait) and "aborted" (<15s and <50 output tokens, e.g. a context-load-
# then-kill with no real work done) dispatches; `excluded` says how many
# of each, and `total_tokens_excluding_aborted` is the raw total_tokens
# minus only the aborted ones' tokens (stalled dispatches did real work
# eventually, so their tokens stay counted). `total_tokens`/`count` remain
# raw/unfiltered -- real cost was incurred either way. p50/p90/max are
# this session's own numbers, not a true cross-session percentile -- see
# stats_dispatch_summary's own docstring. Entries written before
# 2026-09-18 lack the usage sub-fields, before 2026-09-27 lack `sources`/
# `excluded`/`normal_count`/`total_tokens_excluding_aborted`; `rollup`
# treats all of these as zero-contribution / no-exclusions-recorded, not
# an error.
# dispatch_usage: '{"implementer":{"count":3,"total_tokens":150000,"total_tokens_excluding_aborted":150000,"total_duration_ms":30000,"normal_count":3,"excluded":{"stalled":0,"aborted":0},"p50_duration_ms":9500,"p90_duration_ms":11200,"max_duration_ms":11800,"usage":{"input_tokens":1200,"output_tokens":4300,"cache_creation_input_tokens":18000,"cache_read_input_tokens":126500},"by_model":{"claude-sonnet-5":3},"sources":{"posttooluse_foreground":3}}}'
# Optional -- the ORCHESTRATOR's own token overhead for this slice, which
# no hook or script can see directly (only subagent dispatches get that
# visibility). Note the transcript's own periodic
# `<total_tokens>N tokens left</total_tokens>` system-reminder at the
# slice's start and again at its end; the (start - end) delta is a rough,
# directional estimate, not an audited figure. Plain integer, same flat-
# scalar convention as memory_queries_run. Omit if not tracked for this
# slice.
# orchestrator_tokens_delta: 42000
# Optional -- the orchestrator's measured usage for this slice: run
# `scripts/orchestrator-usage.sh --since <slice_started_at>` and record its
# `total_tokens` (includes cache reads, so ~50-100x larger than the delta
# above; `rollup` sums the two fields separately, never together).
# orchestrator_usage_tokens: 3500000
# Optional -- an ISO-8601 timestamp, recorded when this slice's FIRST
# dispatch goes out (architect for a fresh slice). `stats.py rollup`
# computes wall-clock time per slice as (this entry's own `created` field)
# minus this timestamp -- no delta math needed from the orchestrator,
# unlike orchestrator_tokens_delta above. Omit if not tracked for this
# slice; this is velocity, not cost, and measures dispatch-start to
# episodic-entry-write, not dispatch-start to merge.
# slice_started_at: 2026-09-27T01:15:00Z
# Existing tests this slice broke or changed, from the test-writer's report
# and the retarget step: `predicted` = the spec changed the behaviour they
# observe; `mirrored` = the behaviour still holds and they broke only because
# they were tied to implementation. Record zeros. Omit for a slice with no
# test-writer dispatch.
# test_churn_predicted: 0
# test_churn_mirrored: 0
# Use instead of the two stats fields above when the slice's usage logs are
# genuinely unavailable (e.g. the checkout that ran the dispatches is gone).
# Must be a non-empty reason; it satisfies `require_slice_stats`.
# stats_unavailable: "no dispatch usage logged this checkout"
---

## What happened

Describe the event: what was tried, observed, or decided.

## Root cause

(If applicable) why it happened.

## Resolution

What was done about it, if anything.

## Follow-up

Link forward: e.g. "Distilled into `proc-YYYYMMDD-...`" or "Tracked as idea `idea-YYYYMMDD-...`".
