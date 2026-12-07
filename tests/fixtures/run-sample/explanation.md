# update() 怎样选择 DOM 更新方式

## Overview

页面收到新文本后，`update`（`Web/src/preview/main.ts:10`）先问编辑侧要不要推迟，再渲染并把 HTML 切成顶层块，最后在三条路里选一条：按块打补丁、整体替换、不分块整体替换。

## How It Works

<!-- graph: update-modes -->

1. `beforeUpdate`（`Web/src/preview/editing.ts:11`）在输入法组字或预览编辑未追上时返回 `{deferred: true}`，页面保持不动。
2. 已有 `state` 时走 `renderIncremental`，否则走 `renderResult`（`Web/src/preview/main.ts:13`）。结果没有现成的 `segments` 就用 `alignSegments` 重新切块（`Web/src/preview/main.ts:14`）。
3. 切不出块时 `replaceAll` 不带块信息（`Web/src/preview/main.ts:16-18`）；options 字符串不变时调用 `patch`（`Web/src/preview/main.ts:19-22`），抛异常就退回整体替换；其余情况整体替换并重建 `state`（`Web/src/preview/main.ts:27-30`）。
4. 无论哪条路，最后都调用 `afterUpdate`（`editing.ts:16`）。

## Where Things Live

- `Web/src/preview/main.ts:10-34` — `update` 和三种模式的选择。
- `Web/src/preview/main.ts:36,41` — `patch` 与 `replaceAll`。
