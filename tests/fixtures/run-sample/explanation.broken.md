# Broken on purpose

- `update` lives at `Web/src/preview/main.ts:999`.
- `renderMermaid` (`Web/src/preview/editing.ts:4`) draws diagrams.
- The renderer is in `Web/src/render/nope.ts:1`.
