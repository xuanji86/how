# update() 怎样选择 DOM 更新方式

## Overview

页面收到新文本后，`update`（`Web/src/preview/main.ts:10`）先问编辑侧要不要推迟，再渲染并把 HTML 切成顶层块，最后在三条路里选一条：按块打补丁、整体替换、不分块整体替换。

## How It Works

**update() 选择三种 DOM 更新方式**

```mermaid
flowchart TB
  n_before("beforeUpdate<br/><small>editing.ts</small>")
  n_deferred["{deferred: true}<br/><small>页面不动</small>"]
  n_render("renderIncremental / renderResult")
  n_segs("segments 或 alignSegments(splitBlocks(html))")
  n_unsplit["replaceAll(html, null)<br/><small>mode = full-unsplit</small>"]
  n_patch["patch()<br/><small>planPatch + shiftLines，mode = patch</small>"]
  n_full["replaceAll(html, segs)<br/><small>mode = full，重建 state</small>"]
  n_after("收尾<br/><small>shown, afterUpdate, anchorAfterRender, renderMermaid</small>")
  n_before -->|"页面内 IME 或预览编辑未追上"| n_deferred
  n_before -->|"apply"| n_render
  n_render -->|"html + blocks"| n_segs
  n_segs -->|"null（HTML 不平衡）"| n_unsplit
  n_segs -->|"state.options === optionsJSON"| n_patch
  n_segs -->|"无 state 或 options 变了"| n_full
  n_patch -->|"patch 抛异常时兜底"| n_full
  n_unsplit -->|"完成"| n_after
  n_patch -->|"完成"| n_after
  n_full -->|"完成"| n_after
  classDef emphasis fill:#ffe600,stroke:#111,color:#111,stroke-width:2px
  class n_segs emphasis
```

*渲染结果先切成顶层块片段；能切且 options 字符串不变就按块打补丁，否则整体替换，切不出来就不分块整体替换。*

1. `beforeUpdate`（`Web/src/preview/editing.ts:11`）在输入法组字或预览编辑未追上时返回 `{deferred: true}`，页面保持不动。
2. 已有 `state` 时走 `renderIncremental`，否则走 `renderResult`（`Web/src/preview/main.ts:13`）。结果没有现成的 `segments` 就用 `alignSegments` 重新切块（`Web/src/preview/main.ts:14`）。
3. 切不出块时 `replaceAll` 不带块信息（`Web/src/preview/main.ts:16-18`）；options 字符串不变时调用 `patch`（`Web/src/preview/main.ts:19-22`），抛异常就退回整体替换；其余情况整体替换并重建 `state`（`Web/src/preview/main.ts:27-30`）。
4. 无论哪条路，最后都调用 `afterUpdate`（`editing.ts:16`）。

## Where Things Live

- `Web/src/preview/main.ts:10-34` — `update` 和三种模式的选择。
- `Web/src/preview/main.ts:36,41` — `patch` 与 `replaceAll`。
