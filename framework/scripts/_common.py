"""Shared helpers for the memory framework's scripts (validate.py, build_index.py, search.py).

Stdlib only, on purpose: this module travels with framework/ when an agent copies
the directory into a new project, and must not require pip install to run.

Frontmatter format is a deliberately constrained subset of YAML:
  - flat `key: value` pairs, one per line
  - inline lists only: `key: [a, b, c]`
  - no nested maps, no multi-line block scalars, no anchors/tags
This keeps parsing simple enough to hand-write without a YAML dependency.
"""

import json
import os
import re

FRONTMATTER_DELIM = "---"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z?)?$")

# type -> subdirectory name under a memory root
ENTRY_TYPES = {
    "episodic": "episodic",
    "semantic": "semantic",
    "procedural": "procedural",
    "idea": "ideas",
    "inbox": "inbox",
}


def split_frontmatter(text):
    """Return (frontmatter_lines, body_text) for a markdown file's raw text.

    Returns (None, text) if the file has no valid --- frontmatter block.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONTMATTER_DELIM:
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == FRONTMATTER_DELIM:
            fm_lines = lines[1:i]
            body = "\n".join(lines[i + 1 :]).lstrip("\n")
            return fm_lines, body
    return None, text


def _parse_scalar(raw):
    raw = raw.strip()
    if raw == "" or raw == "null" or raw == "~":
        return None
    if (raw.startswith('"') and raw.endswith('"')) or (
        raw.startswith("'") and raw.endswith("'")
    ):
        return raw[1:-1]
    return raw


def _parse_list(raw):
    raw = raw.strip()
    if not (raw.startswith("[") and raw.endswith("]")):
        raise ValueError(f"malformed inline list (expected [a, b, ...] on one line): {raw!r}")
    inner = raw[1:-1].strip()
    if inner == "":
        return []
    items = []
    for part in inner.split(","):
        part = part.strip()
        if (part.startswith('"') and part.endswith('"')) or (
            part.startswith("'") and part.endswith("'")
        ):
            part = part[1:-1]
        items.append(part)
    return items


def parse_frontmatter(fm_lines):
    """Parse the constrained flat-YAML frontmatter lines into a dict.

    Every value is either a string, None, or a list of strings.
    """
    data = {}
    for line in fm_lines:
        if not line.strip() or line.strip().startswith("#"):
            continue
        if ":" not in line:
            raise ValueError(f"malformed frontmatter line (no ':'): {line!r}")
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if value.startswith("["):
            try:
                data[key] = _parse_list(value)
            except ValueError as exc:
                raise ValueError(f"field '{key}': {exc}") from None
        else:
            data[key] = _parse_scalar(value)
    return data


def read_entry(path):
    """Read a markdown entry file, returning (frontmatter_dict, body_text).

    Raises ValueError (message without the path; callers add it) when the file
    is not UTF-8, has no frontmatter block, or its frontmatter is malformed.
    """
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    fm_lines, body = split_frontmatter(text)
    if fm_lines is None:
        raise ValueError("missing --- frontmatter block")
    return parse_frontmatter(fm_lines), body


def iter_entries(memory_root, errors=None):
    """Yield (path, entry_type, frontmatter, body) for every entry under memory_root.

    memory_root is a directory containing episodic/, semantic/, procedural/, ideas/
    (entities/ and working/ are intentionally not entries and are skipped).

    A file that cannot be parsed raises ValueError naming the file, unless
    `errors` is a list: then a message is appended to it and the file is
    skipped, so one bad entry does not hide problems in the rest (validate.py).
    """
    for entry_type, subdir in ENTRY_TYPES.items():
        dir_path = os.path.join(memory_root, subdir)
        if not os.path.isdir(dir_path):
            continue
        for dirpath, _dirnames, filenames in os.walk(dir_path):
            for name in sorted(filenames):
                if not name.endswith(".md"):
                    continue
                path = os.path.join(dirpath, name)
                try:
                    fm, body = read_entry(path)
                except ValueError as exc:
                    if errors is None:
                        raise ValueError(f"{path}: {exc}") from exc
                    errors.append(f"{relpath(memory_root, path)}: cannot be parsed ({exc})")
                    continue
                yield path, entry_type, fm, body


def load_schema(schemas_dir, entry_type):
    path = os.path.join(schemas_dir, f"{entry_type}.schema.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


ENTITY_COLUMNS = ["id", "name", "kind", "aliases", "description", "first_seen"]


def load_entity_rows(memory_root):
    """Parse entities/registry.md's markdown table into a list of row dicts.

    Each dict has keys id/name/kind/aliases/description/first_seen (per
    ENTITY_COLUMNS / entity.schema.json's table_columns). Header and
    separator rows are skipped.
    """
    path = os.path.join(memory_root, "entities", "registry.md")
    rows = []
    if not os.path.isfile(path):
        return rows
    with open(path, "r", encoding="utf-8") as f:
        lines = f.readlines()
    for line in lines:
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or cells[0] in ("id", "---", ""):
            continue
        if set(cells[0]) <= {"-"}:
            continue
        row = dict(zip(ENTITY_COLUMNS, cells + [""] * (len(ENTITY_COLUMNS) - len(cells))))
        rows.append(row)
    return rows


def load_entity_ids(memory_root):
    """Return the set of known entity ids from entities/registry.md."""
    return {row["id"] for row in load_entity_rows(memory_root)}


def relpath(root, path):
    return os.path.relpath(path, root)
