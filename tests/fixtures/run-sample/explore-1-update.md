# Explorer report: page-side update (trimmed sample)

## Components Found
- `update` — `Web/src/preview/main.ts:10`. Entry point the host calls with new Markdown and the options JSON.
- `beforeUpdate` — `Web/src/preview/editing.ts:11`. Returns `{deferred: true}` while composing or while preview edits are pending.
- `afterUpdate` — `Web/src/preview/editing.ts:16`. Clears the pending-edit counter.

## Flow
1. `update` calls `beforeUpdate` (`Web/src/preview/main.ts:11`) and returns early if deferred.
2. Renders with `renderIncremental` or `renderResult` depending on `state` (`Web/src/preview/main.ts:13`).
3. Picks patch / full / full-unsplit (`Web/src/preview/main.ts:16-31`).

## Files Read
- Web/src/preview/main.ts
- Web/src/preview/editing.ts

## Open Questions
- `planPatch` and `shiftLines` live in `dom-patch`, which this slice did not read.
