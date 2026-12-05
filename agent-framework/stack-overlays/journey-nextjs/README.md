# journey-nextjs overlay

Optional Next.js App Router (TypeScript or JavaScript) extractor for `scripts/journey_map.py`. Copy
`journey_nextjs.py` next to `journey_map.py` and `journey_render.py`, copy `templates/journeys.json.template` to
`.claude/journeys.json`, and set `"extractor": "nextjs"`. `test_journey_nextjs.py` (21 tests, stdlib only) runs from
this repo and, copied next to the core scripts, from a project:
`python3 -I agent-framework/stack-overlays/journey-nextjs/test_journey_nextjs.py`.

Suggested config for a `src/app` tree (adjust the roots and the spellings to your code):

```json
{
  "extractor": "nextjs",
  "routes_root": "src/app",
  "scan_roots": ["src/app", "src/components", "src/lib"],
  "exclude": [],
  "extensions": [".tsx", ".ts"],
  "follow_depth": 3,
  "entry_routes": ["/", "/sign-in"],
  "navigation": {"calls": ["redirect"], "jsx_href": ["a", "form"]},
  "backend": [{"kind": "rpc", "call": "supabase.rpc"}],
  "catalog": [],
  "area_regex": "^/([^/\\[(]+)"
}
```

Add your own redirect helpers to `navigation.calls` (for example `redirectResponse`) and
every way your code reaches the backend to `backend` (`client.rpc`, `supabase.from` ...). Entry routes are the ones
reached from outside the app: `/`, auth callbacks, invite links.

## What it reads

- Routes: every `page.*` and `route.*` file under `routes_root` is a `route:` section. Route groups `(app)` are not in
  the URL, `[id]` and `[...slug]` segments are kept as written, and a directory starting with `_` is private. A
  `route.ts` request handler is a route too, so a form post, its redirect and its RPC calls read as one journey (the
  section's File column tells a handler from a page).
- Layouts: `layout.*` files are `layout:` nodes that keep their group segment (`layout:/(app)`), so the root layout and
  the group layouts do not collide. They are navigation sources, never targets.
- Navigation: the top-level `href=` and `action=` of the JSX tags in `navigation.jsx_href` (verb = tag name), and the
  calls in `navigation.calls` (`redirect("/x")`, a helper such as `redirectResponse("/x")`). Resolved forms are the
  core's: a string literal, a template literal with `${}` placeholders, a same-file `const`. `data-action=` and
  `formAction=` are not read. A configured name is skipped when it follows `.` (`NextResponse.redirect(`) or
  `function` (the helper's own declaration).
- Backend calls: `backend` entries of `call` (`supabase.rpc("name")`); a call on a longer chain
  (`ctx.supabase.rpc(`) is not read.
- Imports: relative specifiers only (`./x`, `../y`), so `next/server` is never resolved into the tree.

## Known limits (report-only)

- A target built by a helper function (`href={buildHref(x)}`) is unresolved, which can show a false "no inbound
  navigation".
- `fetch("/api/x")` targets and `Location:` header literals are not read, so a handler reached only by `fetch` shows
  as having no inbound navigation.
- Colocated `*.test.ts(x)` files under the scan roots are scanned, because the core's `exclude` matches path prefixes
  only. A suffix-style exclude in the core would remove this.
- An unescaped apostrophe in JSX text starts a string that blanks the rest of its line, including an href on it.
- Parallel (`@slot`), intercepting (`(.)x`) and catch-all routes are not modelled; a catch-all reads as one dynamic
  segment.
