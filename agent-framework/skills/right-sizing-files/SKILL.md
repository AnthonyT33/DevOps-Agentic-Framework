---
name: right-sizing-files
description: Judges whether a growing file should be split, using cohesion and coupling as the actual criterion rather than line count alone -- grounded in the empirical software-engineering research on module size vs. defect density and in LLM long-context degradation research. Use when a file is approaching or has crossed this project's file-size guideline, when reviewing a "file too long" finding, or when deciding how (not just whether) to split one.
---

Line count is a cheap trigger to go *look* at a file. It is not itself the
criterion for whether to split it. What the evidence actually supports as
predictive of trouble is cohesion and coupling, not raw length — treat this
skill as the "why" and "how to judge," and `.claude/PROJECT.md`'s "File
size" entry as the "what" (this project's size guideline — default
150-500 lines, see PROJECT.md — and its two-tier split process) — don't duplicate that project-specific
process here.

The generated backbone map (`docs/backbone/`, built by `scripts/backbone_map.py`) is
where that trigger is computed: each row shows a file's lines, longest method and
branches, and flags it when lines > 500, a method > 60 lines, branches > 80, or a
group's test:production line ratio > 3.00 (strictly greater; thresholds live in
`.claude/backbone.json`). A flag means "apply this skill", not "split".

## What the human software-engineering research actually shows

The classic empirical work here is on module/file size vs. defect density,
and the finding is more nuanced than "smaller is safer": the relationship
is often **non-monotonic**. Hatton's re-examination of the fault
density/component-size connection (*"Re-examining the Fault
Density-Component Size Connection,"* IEEE Software, 1997) and Malaiya &
Denton's *"Module Size Distribution and Defect Density"* (ISSRE, 2000)
both found defect density per line can *decrease* as modules grow past a
small size — a fixed cost of interface/boundary-crossing defects gets
amortized over more lines — before rising again once modules get very
large. A file that's merely long is not automatically riskier than several
short ones; several short, tightly-interdependent files can concentrate
exactly the interface-crossing defects this research flags.

What's much better supported empirically is that **complexity, coupling,
and cohesion** predict defects and maintenance cost more reliably than
length. A well-factored 600-line file with one clear reason to change can
be safer than two poorly-factored 250-line files that are tightly wired to
each other. This is why `Skill(architecting-systems)` — its Coupling and
Structure references specifically — is the actual technique to reach for
once a split looks warranted; it is not duplicated here.

## What the AI-context research shows (thinner evidence, real mechanism)

For AI-assisted editing specifically, there isn't yet dedicated
peer-reviewed research on "optimal file size for LLM coding" — what exists
is vendor/practitioner guidance (this project's own File-size entry
originally cited exactly one such Medium piece). But there is a real,
adjacent mechanism worth weighing: "Lost in the Middle" (Liu et al.,
*"Lost in the Middle: How Language Models Use Long Contexts,"* 2023/2024)
found LLM recall on long-context tasks stays high for information near the
start or end of a context window and drops sharply for anything buried in
the middle. More directly relevant, LongCodeBench (2025,
arxiv.org/abs/2505.07897) tests long-context code comprehension/repair on
real GitHub issues specifically and found long context is a genuine weak
spot across models on code tasks, not just general text.

Treat this as an argument for keeping a file a model must hold in full to
edit reliably within the high-recall part of context — inferential and
mechanism-based, not a controlled result about file size itself. It adds
weight to splitting a file that's both large AND poorly factored; it isn't
on its own a reason to split a large-but-cohesive file that a human split
wouldn't otherwise justify.

## Decision procedure

When a file crosses this project's size guideline, don't split
automatically — ask, in order:

1. **Cohesion: does this file have one reason to change, or several
   unrelated ones?** If several — split along those seams regardless of
   exact line count; that's the strongest, best-supported signal.
2. **Coupling: how many other files does it reach into, and how many reach
   into it?** High fan-in/fan-out concentrated in one file is itself a
   maintenance risk independent of length — see `Skill(architecting-systems)`'s
   Coupling reference for how to judge and reduce this.
3. **If it's simply long but cohesive and loosely coupled** (a single wide
   enum, a flat config, a long but strictly sequential pipeline) — length
   alone is the weaker signal per the research above. Weigh the AI-context
   editability cost (can a dispatch still edit it reliably) against the
   human coupling/cohesion case before splitting; a split motivated purely
   by hitting a line-count ceiling on an otherwise well-factored file is
   the failure mode this skill exists to prevent.

Once a split is warranted, load `Skill(architecting-systems)` (Structure +
Coupling references) for how to draw the actual boundary, and
`.claude/PROJECT.md`'s "File size" entry for this project's specific
verification mechanics (the lightweight vs. heavier process, the
line-range convention, named exceptions).
