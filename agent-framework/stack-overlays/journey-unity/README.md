# journey-unity overlay

Optional Unity (C#) extractor for `scripts/journey_map.py`, for a game whose screens are C# classes rather than
routes. Copy `journey_unity.py` next to `journey_map.py`, `journey_render.py` and `backbone_csharp.py` from
`../backbone-csharp/` (it loads the C# lexer `blank_csharp` from its own folder), and write `.claude/journeys.json` with `"extractor": "unity"`. Python 3.8+, stdlib only.

## Suggested config

```json
{
  "extractor": "unity",
  "routes_root": "unity/Assets/Scripts/View",
  "scan_roots": ["unity/Assets/Scripts"],
  "exclude": ["unity/Assets/Scripts/Tests"],
  "extensions": [".cs"],
  "follow_depth": 3,
  "entry_routes": ["/MainView"],
  "navigation": {"calls": [], "jsx_href": []},
  "backend": [
    {"kind": "session", "member_of": "GameSession"}
  ],
  "catalog": []
}
```

## What it reads

- Screens: a file under `routes_root` whose name ends in `Panel` or `View`. The route is `/` + the file name.
- Navigation: `new <Name>Panel(`, labelled with the enclosing type member, and any call named in `navigation.calls`
  whose first argument is a string literal.
- Backend calls: `backend` entries of `call` or `member_of` (a type name or a field name).
- Imports: C# has none, so an identifier starting with a capital resolves to `<Identifier>.cs` in the file's folder or
  a parent folder.

Comments and strings are blanked before matching. `navigation.jsx_href` and `catalog` exit 2.

## Known limits

- Edges and calls are a "possible path": following same-named files over-approximates, so a panel can list calls
  made by a file it only references.
- A button callback's edge is credited to the file that constructs the target, not to the panel holding the button.
  Describe such flows in `docs/journeys/NOTES.md`.
- A type declared in a file of another name, or only in a sibling folder, is not followed. Target-typed `new(...)`
  and generic panel types are not read.
- A block-bodied comparison operator (`operator ==`, `<=`, ...) can make the next member's verb read `operator`.
- A comment after a literal argument (`Call("x" /* c */)`) leaves that call unresolved.
- `_field!.Method()` and generic calls (`_field.Get<int>()`) are not counted as backend calls.

Tests: `PYTHONPATH=. python3 -m unittest test_journey_unity` from this folder. Origin: a Unity game project (23 tests there, reviewer-approved).
