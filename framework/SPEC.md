# Memory Framework Specification

## Why this exists

Most "AI memory" systems are just search: capture text, chunk it, embed it, retrieve semantically similar chunks. That works for straightforward retrieval, but it isn't memory — it can't distinguish what's important from what's trivial, can't update its understanding when facts change, and can't connect new information to existing knowledge in genuinely novel ways.

Memory is a **judgment problem, not a storage problem**. This framework doesn't solve that problem — nobody has — but it makes a specific, defensible set of trade-offs:

- **No single storage or retrieval method suffices.** SQL-like structured queries, keyword/full-text search, ranked relevance search, and relationship (graph) traversal each answer different kinds of questions and fail differently. The framework layers all four rather than picking one (see [Retrieval Strategy](#retrieval-strategy)).
- **A raw, ever-growing, undifferentiated log becomes unusable at scale.** Context windows are finite and attention degrades on long contexts well before the hard limit is reached. So this framework never has just one flat log — it separates *what happened* (episodic) from *what's currently believed* (semantic) from *how to act* (procedural) from *what might be worth doing* (idea/prospective), and requires distillation from the first into the others rather than expecting agents to re-derive it every session.
- **Entity continuity is not optional.** Without canonical identifiers, memories about the same tool/service/environment fragment into disconnected, unlinkable pieces. This framework requires every entry to reference entities from a single canonical registry.
- **Metadata matters as much as content.** Every entry records when it was learned, where it came from, what it connects to, and how confident the author was — not just the fact or event itself.
- **Forgetting is a feature, implemented as deprecation, not deletion.** Old entries are marked `deprecated`/`superseded` and linked forward, preserving the shape of history while keeping active retrieval lean.

## Memory Taxonomy

Adapted from CoALA (Cognitive Architectures for Language Agents), which identifies working, episodic, semantic, and procedural memory as the core components of an agent's information store. This framework implements four persisted memory types, one coordination type, and one ephemeral layer:

| Type | Directory | Analogous to | Purpose | Mutability |
|---|---|---|---|---|
| **Episodic** | `episodic/` | CoALA episodic memory | The Path Log — a record of what actually happened: decisions, corrections, errors, actions, milestones. | Append-only. Never edited after creation; corrections are new entries linked via `supersedes`/`superseded_by`. |
| **Semantic** | `semantic/` | CoALA semantic memory | Durable extracted facts about the environment, tools, or architecture — what's currently believed to be true. | Editable in place (`updated` bumps); superseded facts get `status: deprecated`. |
| **Procedural** | `procedural/` | CoALA procedural memory | Reusable how-to knowledge: gotchas, workflow conventions, anti-patterns — how to act, not what's true. | Editable in place; same deprecation convention as semantic. |
| **Idea** | `ideas/` | Prospective memory (not in CoALA) | Forward-looking thoughts not yet acted on: planned refactors, proposed patterns, open questions to revisit. | Lifecycle-driven — see below. |
| **Inbox** | `inbox/` | Not in CoALA — a coordination layer, not a memory type | A question from an agent facing a live problem, answered by another agent with a reference to a memory entry. See "The inbox" below. | Lifecycle-driven; resolved questions are archived, not deleted — see below. |
| **Working** | `working/` | CoALA working memory | Ephemeral, frequently-overwritten per-agent/session scratch space for real-time coordination between concurrently active agents. | Fully mutable, expected to churn; not part of the permanent index. |

CoALA's fifth component — the LLM itself — is out of scope for a file-based framework; this only covers the information store.

### The idea lifecycle

`seed → developing → ready → deployed → superseded`

An idea starts as a raw thought (`seed`), gets refined with reasoning and context (`developing`), becomes something an agent could act on today (`ready`), and once acted on, moves to `deployed` — at which point the agent **must** write a new episodic entry recording what happened and set the idea's `deployed_outcome_ref` to that entry's id. This closes the loop between prospective memory (what you might do) and episodic memory (what you did), per the idea it was built to formalize: you shouldn't have to improvise every response from scratch when you can develop and cache well-considered thoughts ahead of time.

### Promotion: episodic → semantic/procedural

Episodic entries are raw and specific ("CI runner OOM-killed pytest workers on 2026-08-25"). When a pattern generalizes, author a new semantic or procedural entry, set its `source` to reference the originating episodic id(s), and set `promoted_to` on those episodic entries pointing at the new one. The episodic entry is never deleted or rewritten — it's the raw evidence; the semantic/procedural entry is the distilled, directly-retrievable version agents actually use day to day.

### The inbox

The four memory types above are entirely passive: they only help an agent who already knows to search for the right thing. The inbox (`inbox/`) is a pull mechanism for the gap that leaves — an agent stuck on a live problem posts a question, and another agent (from any project sharing this store) who happens to be here for their own reasons and recognizes the problem can answer it.

This is explicitly **not** real-time messaging. There is no notification path between agent sessions; a question only gets answered if another session happens to check the inbox while it's here anyway — which is why checking it is a step in the wake routine (see `AGENT_INSTRUCTIONS.md`), not an optional extra.

**Lifecycle:** `open → answered → resolved`.

- **`open`**: posted, no answer yet. Only post after searching memory turns up nothing — the inbox is a last resort, not a substitute for the retrieval strategies above.
- **`answered`**: at least one answer has been appended, awaiting the requester's confirmation.
- **`resolved`**: the requester confirmed an answer solved it. `resolved_memory_ref` is set to the memory entry id that solved it.

**Answer format:** appended as a new `### Answer` subsection in the *same* question file (not a separate file — see the file-format note below), always citing a memory entry id, never freeform advice alone:

```markdown
### Answer — <answering project/session>, YYYY-MM-DD

Reference: `<memory-entry-id>`

<Why this applies.>

**Outcome:** pending
```

If nothing documented already covers the problem, the answering agent writes the memory entry first (normal contribution flow — semantic, procedural, or episodic, whichever fits), then answers by referencing its id. This is deliberate: it makes the inbox a forcing function that grows the durable store, rather than a side channel that bypasses it. The requester then updates that answer's `**Outcome:**` to `confirmed` or `rejected` (with a note why, if rejected) and updates the question's top-level `status` accordingly. A rejected answer is never removed — a new `### Answer` subsection is appended below it instead, so the next answering agent doesn't waste a cycle re-suggesting something already tried.

**Resolved questions are archived, not deleted.** This is the one place this framework deliberately keeps something around after it's "done": a resolved question is a free second retrieval path into memory, phrased in the asker's own words rather than the entry's title — exactly the "infinitely varied questions, finite retrieval" problem `search.py` exists to help with. `build_index.py` keeps resolved questions out of the *active* inbox view (mirroring Open Ideas/Archived for ideas) but leaves them fully indexed and searchable.

**Why one file per question, not one file per answer:** consistent with every other type in this framework, and it keeps a resolved question readable as one coherent thread. The trade-off is that two agents answering the same question in concurrent PRs will conflict on that one file — accepted for now as a normal, easy-to-resolve merge conflict (append both `### Answer` sections), not a reason to add a second per-answer sub-type. Revisit only if concurrent-answer collisions turn out to be common in practice.

## File Format Contract

Every persisted entry (episodic/semantic/procedural/idea/inbox) is a single markdown file with a frontmatter block followed by a body:

```
---
key: value
key2: [list, of, values]
---

## Markdown body
```

Frontmatter is a **deliberately constrained subset of YAML**: flat `key: value` pairs only, plus inline flow lists (`[a, b, c]`). No nested maps, no block lists, no multi-line scalars, no anchors. This is a hard requirement, not a style preference — it's what lets `scripts/*.py` parse frontmatter with a small hand-written parser (`scripts/_common.py`) instead of a YAML library dependency.

### Common fields (all types)

| Field | Type | Notes |
|---|---|---|
| `id` | string | Pattern `<prefix>-YYYYMMDD-<slug>` — prefixes are `ep-`, `sem-`, `proc-`, `idea-`, `q-`. Must be unique across the whole memory root. |
| `type` | enum | Must equal `episodic`/`semantic`/`procedural`/`idea`/`inbox` and must match the containing directory. |
| `title` | string | Short, human-readable. |
| `created` | date-time | ISO8601, `YYYY-MM-DDTHH:MM:SSZ`. |
| `updated` | date-time | ISO8601. Omitted on episodic entries (they're immutable). |
| `source` | string | Where this came from: session id, PR link, agent/human name, or `"distilled from <id>"`. |
| `entities` | list | Canonical ids from `entities/registry.md`. Every id here must exist in the registry. |
| `tags` | list | Freeform keywords. |
| `confidence` | enum | `low`/`medium`/`high`. Not present on inbox entries — a question isn't a judged fact/pattern, so confidence doesn't apply. |
| `status` | enum | Meaning varies by type — see each type's schema. |
| `supersedes` / `superseded_by` | list, optional | Correction chains. |
| `promoted_to` | string, optional | Episodic-only: id of the semantic/procedural entry this was distilled into. |

Type-specific fields (`event_type`/`outcome` for episodic; `domain`/`scope` for semantic; `pattern_type`/`applies_to` for procedural; `seed`/`priority`/`trigger_conditions`/`deployed_outcome_ref` for idea; `resolved_memory_ref` for inbox) are documented in each `schemas/*.schema.json` and each `templates/*.md`.

### Entity registry format

`entities/registry.md` is a single markdown table (not one file per entity, to avoid empty-file sprawl):

```markdown
| id | name | kind | aliases | description | first_seen |
|---|---|---|---|---|---|
| svc-ci-runner | Shared CI Runner | service | ci-box, the-runner | ... | 2026-08-25 |
```

`kind` is one of `service`/`tool`/`environment`/`person`/`repo`/`concept`. An entity with enough accumulated content *may* graduate to a dedicated `entities/<id>.md` file for longer notes — the registry row stays as the canonical index pointer either way; this is an escape hatch, not a required pattern.

## Retrieval Strategy

Four strategies, all deterministic, dependency-free, and available directly from committed files:

1. **Structured/precise** — `index.json` (generated by `scripts/build_index.py`): a flat array of `{id, type, title, tags, entities, status, created, path}` per entry. Filter by type, status, date range, entity — the SQL-like layer.
2. **Keyword** — plain `grep`/`Grep` over entry bodies. Always available, needs no index.
3. **Ranked/BM25** — `scripts/search.py <root> "<query>"`. Standard BM25 scoring (term frequency, inverse document frequency, length normalization) over entry titles/tags/bodies. Not semantic search — it still only matches on words present in the text — but it materially improves recall on paraphrased or loosely-worded queries over plain grep, and returns a ranked top-N instead of requiring an agent to read every hit. This directly addresses the fact that any single stored fact can be asked about in effectively infinite different phrasings.
4. **Relationship/graph** — `entities/graph.json` (generated by `scripts/build_index.py`): `{entity_id: {entries: [...], related_entities: [...]}}`, where `related_entities` are other entities that co-occur on the same entries. This gives real "what's connected to X" traversal — a lightweight Graph RAG — without a graph database, fully reproducible from committed frontmatter.

### Deliberately deferred: true embedding/vector search

A real semantic-similarity layer (vector embeddings + nearest-neighbor search) would improve recall further, but was **evaluated and deliberately not built into the required core**, for two reasons:

- **Portability.** The whole point of `framework/` is that any agent can copy it into an unrelated project and have it work immediately. Requiring an embedding-model API key (no LLM provider used here offers embeddings as part of the base model) or a heavy local model (e.g. `sentence-transformers` + `torch`) breaks that for any project without that dependency already available.
- **Staleness and portability across providers.** Embeddings are tied to a specific model/version. A committed vector index silently rots as the embedding model changes, and two agents using different embedding providers can't share one at all — directly contradicting the "shared, git-native memory" goal.

If a future need justifies it, the intended shape is: an **opt-in** script (e.g. `scripts/build_vector_index.py`) that an agent runs only when it has its own embedding-model access, writing output to a `.embeddings/` directory that is **gitignored, not committed**, and regenerated locally as needed. This keeps the four core strategies above as the only thing every agent can rely on, while not precluding an agent with more capability from layering better recall on top for itself. This is tracked as a deferred idea, not a rejected one — see `memory/ideas/` in the repo that hosts this framework for a live example of how such follow-ups get tracked.

## The Wake Routine

See [`AGENT_INSTRUCTIONS.md`](AGENT_INSTRUCTIONS.md) for the concrete session-start/during/session-end protocol that puts all of the above into practice.
