#!/usr/bin/env python3
"""BM25-ranked keyword search over memory entry bodies.

Usage:
    python search.py <memory_root> "<query>" [--top N]

Pure stdlib (tokenize -> term frequency -> inverse document frequency ->
standard BM25 scoring). This is not semantic search -- it still only matches
on words that appear in the text -- but ranking by BM25 score instead of
plain substring/grep matching gives noticeably better recall on paraphrased
or loosely-worded queries, and returns a ranked top-N instead of requiring
an agent to read every grep hit.

Every call appends one line to `<memory_root>/.search_log.jsonl` (see
`log_query()` below) -- a local, gitignored, append-only record of what was
searched and whether anything scored. This is query/hit-rate telemetry
only, not a judgment of usefulness: nothing here knows whether a result an
agent saw was actually acted on. See `stats.py` for summarizing this log,
and `AGENT_INSTRUCTIONS.md`/`CONTRIBUTING.md` for how the orchestrator
folds a task's query/hit counts, plus which entry ids agents self-report as
actually used, into that task's episodic entry at write time.
"""

import json
import math
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402

TOKEN_RE = re.compile(r"[a-z0-9]+")
K1 = 1.5
B = 0.75
LOG_FILENAME = ".search_log.jsonl"


# Deprecated/superseded entries stay searchable but rank below active ones.
DEPRECATED_FACTOR = 0.5


def tokenize(text):
    return TOKEN_RE.findall(text.lower())


def build_corpus(memory_root):
    docs = []
    for path, entry_type, fm, body in _common.iter_entries(memory_root):
        searchable = " ".join(
            [
                fm.get("title") or "",
                " ".join(fm.get("tags") or []),
                body,
            ]
        )
        tokens = tokenize(searchable)
        docs.append(
            {
                "id": fm.get("id"),
                "type": entry_type,
                "title": fm.get("title"),
                "path": _common.relpath(memory_root, path).replace(os.sep, "/"),
                "tokens": tokens,
                "length": len(tokens),
                "deprecated": fm.get("status") == "deprecated"
                or (entry_type == "idea" and fm.get("status") == "superseded"),
            }
        )
    return docs


def bm25_rank(docs, query, top_n):
    query_terms = tokenize(query)
    n_docs = len(docs)
    if n_docs == 0 or not query_terms:
        return []

    avgdl = sum(d["length"] for d in docs) / n_docs

    doc_freq = {}
    term_freqs = []
    for d in docs:
        tf = {}
        for tok in d["tokens"]:
            tf[tok] = tf.get(tok, 0) + 1
        term_freqs.append(tf)
        for term in set(query_terms):
            if tf.get(term, 0) > 0:
                doc_freq[term] = doc_freq.get(term, 0) + 1

    idf = {}
    for term in set(query_terms):
        n_qi = doc_freq.get(term, 0)
        idf[term] = math.log((n_docs - n_qi + 0.5) / (n_qi + 0.5) + 1)

    scored = []
    for d, tf in zip(docs, term_freqs):
        score = 0.0
        dl = d["length"] or 1
        for term in query_terms:
            f = tf.get(term, 0)
            if f == 0:
                continue
            numerator = f * (K1 + 1)
            denominator = f + K1 * (1 - B + B * dl / avgdl)
            score += idf[term] * (numerator / denominator)
        if d.get("deprecated"):
            score *= DEPRECATED_FACTOR
        if score > 0:
            scored.append((score, d))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return scored[:top_n]


def log_query(memory_root, query, top_n, results):
    """Append one JSONL line recording this search to <memory_root>/.search_log.jsonl.

    Best-effort: a logging failure (read-only filesystem, disk full) must
    never break the search itself, so this swallows any exception.
    Attribution (`role`) comes from the AGENT_ROLE env var when a dispatch
    prompt sets it (e.g. "architect", "reviewer") -- optional, defaults to
    "unknown" rather than requiring every caller to pass it explicitly.

    `top_score` is the top hit's raw BM25 score (0.0 when there were no
    hits) -- `bm25_rank()` already computes it, this just stops discarding
    it before logging. It exists so `stats.py log` can report the actual
    score distribution instead of only the score>0 "hit" bar, which is
    mechanically low and was never recalibrated against anything.
    """
    try:
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "role": os.environ.get("AGENT_ROLE", "unknown"),
            "query": query,
            "top_n": top_n,
            "hit_count": len(results),
            "top_hit_ids": [d["id"] for _, d in results[:3]],
            "top_score": results[0][0] if results else 0.0,
        }
        log_path = os.path.join(memory_root, LOG_FILENAME)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def main():
    args = [a for a in sys.argv[1:] if a != "--top"]
    top_n = 10
    if "--top" in sys.argv:
        idx = sys.argv.index("--top")
        top_n = int(sys.argv[idx + 1])
        args = [a for a in sys.argv[1:] if a not in (sys.argv[idx], sys.argv[idx + 1])]

    if len(args) != 2:
        print(__doc__)
        return 1
    memory_root, query = args

    if not os.path.isdir(memory_root):
        print(f"error: {memory_root} is not a directory")
        return 1

    docs = build_corpus(memory_root)
    results = bm25_rank(docs, query, top_n)
    log_query(memory_root, query, top_n, results)

    if not results:
        print("No results.")
        return 0

    for score, d in results:
        print(f"{score:6.3f}  {d['id']:<32} ({d['type']})  {d['title']}  [{d['path']}]"
              + ("  (deprecated)" if d.get("deprecated") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
