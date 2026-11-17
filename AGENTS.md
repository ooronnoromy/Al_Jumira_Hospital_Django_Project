# Focused project edits

- Read `docs/PROJECT_MAP.md` first for project orientation. For a specific feature, read only its relevant row and files.
- User preference: minimize token use and change only the requested section. Avoid unrelated refactors, reformatting, renames, and broad scans.
- `docs/PROJECT_INDEX.json` is a lookup index, not reading material: query the needed file entry with Python instead of dumping the whole file. It records Python symbol ranges, template dependencies, ordered asset references, and asset comment locations.
- Confirm indexed locations against current source before editing; the map and index are snapshots and may become stale.
- Trace the requested route to its actual handler, template/includes, and loaded styles/scripts. Some templates contain substantial inline JavaScript.
- Prefer page-specific CSS and scoped selectors. Shared styles, navigation, authentication, SQL adapters, and models affect multiple features; edit them only when the request requires it.
- Preserve unrelated user changes. Do not inspect `.env` values, patient databases, or private uploads for ordinary code/design work.
- Use relevant existing checks for behavior changes. Documentation-only changes do not require a full application test run. Never migrate, import, deploy, or modify patient records merely to inspect the project.
- Keep the map current when a requested change materially changes file ownership or shared architecture. Do not regenerate the full index for every small edit.
