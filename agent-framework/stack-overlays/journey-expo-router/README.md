# journey-expo-router overlay

Optional Expo Router (React Native / web, TypeScript or JavaScript) extractor for `scripts/journey_map.py`. Copy
`journey_expo_router.py` next to `journey_map.py` and `journey_render.py`, copy `templates/journeys.json.template` to
`.claude/journeys.json`, and keep `"extractor": "expo_router"` in it. The core loads `journey_<name>.py` from its own
directory for whatever name the config gives, so another stack adds a `journey_<stack>.py` the same way. An extractor
must define `classify`, `analyze`, `match_route`, `display_target`, `resolve_import` and `catalog_names` (see the
module docstring); a missing file or function exits 2 and names it.

## What it reads

- Routes: one screen per file under `routes_root`, with `index` folded into its directory and dynamic segments
  (`[id]`) kept as written. `_layout` files are layouts (navigation sources, never targets). Files starting with `_`
  or `+` are not routes.
- Navigation: calls named in `navigation.calls` (for example `router.push`) and the `href` of the JSX tags named in
  `navigation.jsx_href` (for example `Link`). Resolved forms: a string literal, a template literal with `${}`
  placeholders (each placeholder matches one dynamic segment), and a `const` bound once to a literal in the same file,
  used as the whole argument or as a leading `${NAME}`. Query strings and fragments are stripped. A static segment
  beats a dynamic one.
- Backend calls: `backend` entries of `call` (first argument is a string literal) or `member_of` (`api.reads.foo()`).
  `catalog` entries list the names a backend file defines (the keys one level inside a `{` block), so a defined name
  no route reaches is reported.
- Imports: relative specifiers only, resolved as `spec` plus each configured extension in order, then
  `spec/index` plus each extension.

Comments and the insides of strings are blanked before matching, so a call inside either is never read.

## Rules worth knowing

- Anything that cannot be read statically is listed as **unresolved**, with its file and expression, and is never
  guessed: a variable, a conditional, a call result (`router.push(pathFor(id))`), an object `href`, a leading
  `${obj.base}`, a placeholder mixed into a segment (`/x-${id}`).
- **Duplicate routes exit 2.** Two files that give the same route or layout (`app/foo.tsx` and `app/foo/index.tsx`, or
  `_layout.tsx` and `_layout.ts`) stop the run with `journey_map: A and B both give route /foo`. Rename one; the
  generator does not pick.
- Other exit-2 cases: unknown config keys (also inside `backend`, `catalog` and `navigation`), an `entry_routes` value
  that is not a screen, a `catalog` start line that matches nothing, a missing sibling module, and an output directory
  that cannot be written. Exit 1 only ever means "stale" (`--check`).

## Known limitation: helper-function hrefs

A route returned by a helper (`router.push(familyRoute(id))`, `href={routes.home()}`) is listed as unresolved, so the
screen it reaches can show a false "no inbound navigation" finding. The extractor does not follow function bodies.
Until it does, either call the router with a literal path where a person reaches a screen, or read the finding against
the unresolved list of the screens that use the helper before acting on it. Resolving helper hrefs is planned in the
project where the extractor was proven, then to be ported back here.
