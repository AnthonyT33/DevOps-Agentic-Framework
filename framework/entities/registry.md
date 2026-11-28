# Entity Registry

The canonical list of entities this memory store references. Every `entities:` field in every episodic/semantic/procedural/idea entry must resolve to an `id` in this table — enforced by `scripts/validate.py`.

`kind` is one of: `service`, `tool`, `environment`, `person`, `repo`, `concept`.

| id | name | kind | aliases | description | first_seen |
|---|---|---|---|---|---|
