#!/usr/bin/env python3
"""Validate all memory entries under a given root against the framework's schemas.

Usage:
    python validate.py <memory_root> [<memory_root> ...]
    python validate.py --stats-block-only <memory_root> <entry_path> [<entry_path> ...]

Checks, per entry:
  - frontmatter parses (a file that does not is reported, not a crash)
  - `type` matches the directory it lives in
  - all schema-required fields are present
  - enum/pattern-constrained fields match their schema
  - `id` matches the type's id pattern and is unique across the whole root
  - date fields match YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ
  - every entry in `entities:` resolves to a row in entities/registry.md
  - every id referenced in supersedes/superseded_by/promoted_to/deployed_outcome_ref
    resolves to a real entry id somewhere in the root

Optional per-root settings live in <memory_root>/config.json. Its only key,
`require_slice_stats` {start_date, slice_id_pattern}, makes every episodic
entry whose id matches the pattern and whose `created` date is on or after
start_date carry `dispatch_usage` + `memory_queries_run`, or a non-empty
`stats_unavailable`. No config (or no such key) leaves the rule off; a
malformed config is itself a validation failure. `--stats-block-only`
applies only that rule, only to the named episodic entries.

Exits 0 with "OK" on success, prints a report and exits 1 on any failure.
Implements only the small subset of JSON-Schema semantics the schema files
use: required, properties[].type/enum/pattern. No external dependency.
"""

import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common  # noqa: E402

SCHEMAS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "schemas")

CONFIG_FILENAME = "config.json"
CONFIG_KEYS = {"require_slice_stats"}
RULE_KEYS = {"start_date", "slice_id_pattern"}

CROSS_REF_FIELDS = ["supersedes", "superseded_by", "promoted_to", "deployed_outcome_ref", "resolved_memory_ref"]


def check_value(errors, where, field, value, spec):
    if value is None:
        return
    vtype = spec.get("type")
    if vtype == "array":
        if not isinstance(value, list):
            errors.append(f"{where}: field '{field}' should be a list, got {value!r}")
            return
    else:
        if isinstance(value, list):
            errors.append(f"{where}: field '{field}' should be a scalar, got a list {value!r}")
            return
        enum = spec.get("enum")
        if enum is not None and value not in enum:
            errors.append(f"{where}: field '{field}' = {value!r} not in allowed set {enum}")
        pattern = spec.get("pattern")
        if pattern is not None and not re.match(pattern, value):
            errors.append(f"{where}: field '{field}' = {value!r} does not match pattern {pattern!r}")
        if spec.get("format") == "date-time":
            if not _common.DATE_RE.match(value):
                errors.append(f"{where}: field '{field}' = {value!r} is not a valid ISO8601 date/datetime")


def validate_entity_registry(memory_root):
    """Validate entities/registry.md rows against schemas/entity.schema.json's column_rules."""
    errors = []
    where = os.path.join("entities", "registry.md")
    schema = _common.load_schema(SCHEMAS_DIR, "entity")
    rules = schema.get("column_rules", {})
    seen = {}
    for row in _common.load_entity_rows(memory_root):
        rid = row.get("id", "")
        if not rid:
            errors.append(f"{where}: row with empty id")
            continue
        if rid in seen:
            errors.append(f"{where}: duplicate entity id '{rid}'")
        else:
            seen[rid] = True
        id_pattern = rules.get("id", {}).get("pattern")
        if id_pattern and not re.match(id_pattern, rid):
            errors.append(f"{where}: entity id {rid!r} does not match pattern {id_pattern!r}")
        kind = row.get("kind", "")
        kind_enum = rules.get("kind", {}).get("enum")
        if kind_enum and kind not in kind_enum:
            errors.append(f"{where}: entity '{rid}' kind={kind!r} not in allowed set {kind_enum}")
        first_seen = row.get("first_seen", "")
        if first_seen and not _common.DATE_RE.match(first_seen):
            errors.append(f"{where}: entity '{rid}' first_seen={first_seen!r} is not a valid ISO8601 date")
    return errors


def load_config(memory_root):
    """Return (stats_rule, errors). stats_rule is None when the rule is off."""
    path = os.path.join(memory_root, CONFIG_FILENAME)
    if not os.path.isfile(path):
        return None, []
    try:
        with open(path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as exc:
        return None, [f"{CONFIG_FILENAME}: cannot be read as JSON ({exc})"]
    if not isinstance(cfg, dict):
        return None, [f"{CONFIG_FILENAME}: top level must be an object"]
    errors = [f"{CONFIG_FILENAME}: unknown key {k!r}" for k in sorted(cfg) if k not in CONFIG_KEYS]
    raw = cfg.get("require_slice_stats")
    if raw is None:
        return None, errors
    if not isinstance(raw, dict):
        return None, errors + [f"{CONFIG_FILENAME}: require_slice_stats must be an object"]
    errors += [f"{CONFIG_FILENAME}: require_slice_stats has unknown key {k!r}" for k in sorted(raw) if k not in RULE_KEYS]
    start = raw.get("start_date")
    pattern = raw.get("slice_id_pattern")
    compiled = None
    try:
        if not (isinstance(start, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", start)):
            raise ValueError
        datetime.strptime(start, "%Y-%m-%d")
    except ValueError:
        errors.append(f"{CONFIG_FILENAME}: require_slice_stats.start_date must be a valid YYYY-MM-DD date, got {start!r}")
    try:
        if not isinstance(pattern, str):
            raise TypeError("must be a string")
        compiled = re.compile(pattern)
    except (re.error, TypeError) as exc:
        errors.append(f"{CONFIG_FILENAME}: require_slice_stats.slice_id_pattern is not a valid regex ({exc})")
    if errors:
        return None, errors
    return {"start_date": start, "pattern": compiled}, []


def _scalar_str(value):
    return value if isinstance(value, str) else None


def _usage_problem(value):
    raw = _scalar_str(value)
    if raw is None:
        return "missing" if value is None else "must be a JSON string"
    try:
        usage = json.loads(raw)
    except ValueError:
        return "not valid JSON"
    if not isinstance(usage, dict) or not usage or not all(isinstance(v, dict) for v in usage.values()):
        return "must be a non-empty JSON object of per-role objects"
    return None


def _queries_problem(value):
    raw = _scalar_str(value)
    if raw is None:
        return "missing" if value is None else "must be a non-negative integer"
    return None if re.fullmatch(r"\d+", raw) else "must be a non-negative integer"


def check_slice_stats(where, fm, rule):
    """Errors for one episodic entry under the require_slice_stats rule."""
    eid = fm.get("id")
    created = fm.get("created")
    if not isinstance(eid, str) or not rule["pattern"].search(eid):
        return []
    if not isinstance(created, str) or not _common.DATE_RE.match(created):
        return []
    if created[:10] < rule["start_date"]:
        return []
    problems = [
        f"{name} ({why})"
        for name, why in (
            ("dispatch_usage", _usage_problem(fm.get("dispatch_usage"))),
            ("memory_queries_run", _queries_problem(fm.get("memory_queries_run"))),
        )
        if why
    ]
    if not problems:
        return []
    reason = fm.get("stats_unavailable")
    if isinstance(reason, str) and reason.strip():
        return []
    return [
        f"{where}: slice stats required (created on or after {rule['start_date']}): "
        f"{'; '.join(problems)}; or set a non-empty stats_unavailable explaining why none exist"
    ]


def validate_stats_block_only(memory_root, paths):
    rule, errors = load_config(memory_root)
    if rule is None:
        return errors
    episodic = os.path.join(os.path.abspath(memory_root), "episodic")
    for path in paths:
        full = os.path.abspath(path)
        if os.path.commonpath([episodic, full]) != episodic:
            continue
        where = _common.relpath(os.path.abspath(memory_root), full)
        try:
            fm, _body = _common.read_entry(full)
        except (OSError, ValueError) as exc:
            errors.append(f"{where}: cannot be read ({exc})")
            continue
        errors.extend(check_slice_stats(where, fm, rule))
    return errors


def validate_root(memory_root):
    stats_rule, errors = load_config(memory_root)
    seen_ids = {}
    all_ids = set()
    # A malformed file is reported as a validation error and skipped, not raised.
    entries = list(_common.iter_entries(memory_root, errors=errors))

    # First pass: collect all ids so cross-references can be resolved regardless of order.
    for path, entry_type, fm, _body in entries:
        eid = fm.get("id")
        if eid:
            all_ids.add(eid)

    entity_ids = _common.load_entity_ids(memory_root)
    errors.extend(validate_entity_registry(memory_root))

    for path, entry_type, fm, _body in entries:
        where = _common.relpath(memory_root, path)
        schema = _common.load_schema(SCHEMAS_DIR, entry_type)

        declared_type = fm.get("type")
        if declared_type != entry_type:
            errors.append(
                f"{where}: frontmatter type={declared_type!r} does not match directory (expected {entry_type!r})"
            )

        for field in schema.get("required", []):
            if fm.get(field) in (None, [], ""):
                errors.append(f"{where}: missing required field '{field}'")

        for field, spec in schema.get("properties", {}).items():
            if field in fm:
                check_value(errors, where, field, fm[field], spec)

        eid = fm.get("id")
        if eid:
            if eid in seen_ids:
                errors.append(f"{where}: duplicate id '{eid}' (also used by {seen_ids[eid]})")
            else:
                seen_ids[eid] = where

        if stats_rule and entry_type == "episodic":
            errors.extend(check_slice_stats(where, fm, stats_rule))

        for ent in fm.get("entities") or []:
            if ent not in entity_ids:
                errors.append(f"{where}: entity '{ent}' not found in entities/registry.md")

        for field in CROSS_REF_FIELDS:
            raw = fm.get(field)
            if raw is None:
                continue
            refs = raw if isinstance(raw, list) else [raw]
            for ref in refs:
                if ref and ref not in all_ids:
                    errors.append(f"{where}: field '{field}' references unknown id '{ref}'")

        if entry_type == "inbox" and fm.get("status") == "resolved" and not fm.get("resolved_memory_ref"):
            errors.append(f"{where}: status is 'resolved' but 'resolved_memory_ref' is not set")

    return errors


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 1

    all_errors = []
    if args[0] == "--stats-block-only":
        if len(args) < 3:
            print(__doc__)
            return 1
        if not os.path.isdir(args[1]):
            all_errors.append(f"{args[1]}: not a directory")
        else:
            all_errors.extend(validate_stats_block_only(args[1], args[2:]))
    else:
        for root in args:
            if not os.path.isdir(root):
                all_errors.append(f"{root}: not a directory")
                continue
            all_errors.extend(validate_root(root))

    if all_errors:
        print(f"FAILED: {len(all_errors)} issue(s) found\n")
        for e in all_errors:
            print(f"  - {e}")
        return 1

    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
