# Page Prompt Template

Use this template to build the prompt for the `how:how-page` subagent. Fill in the placeholders. Only used when the user asked for a page.

---

Turn a finished architectural explanation into one web page.

## Inputs

- Explanation (Markdown, already citation-checked): `{EXPLANATION_PATH}`
- Diagrams (JSON, schema in `{GRAPHS_SCHEMA_PATH}`): `{GRAPHS_PATH}`
- Write the page to: `{PAGE_PATH}`
- Check it with exactly: `python3 {CHECK_PAGE_SCRIPT} {PAGE_PATH} --graphs {GRAPHS_PATH}`

Read both inputs in full first. Run the check after writing; fix every error and rerun, up to three rounds. Reply with the page path, the checker's summary line, and any error you could not fix.

## Content

The page is the explanation, set well. It adds no facts.

- Keep the explanation's sections and their order. Do not add an introduction, summary, "key takeaways" or anything else the explanation does not say. Do not look things up in the code.
- Keep every `path:line` citation, as `<code>`.
- Each `<!-- graph: ID -->` line in the explanation is where that graph's figure goes. A graph with no placeholder goes after the section that discusses it.
- Language: the explanation's.

## What the host allows

The page may be published as a claude.ai artifact, which runs it in a sandboxed frame under a strict content policy. Build it to work there and from a local file alike.

- One complete HTML file that begins with `<!DOCTYPE html>`, with a short `<title>` and `<meta name="viewport" content="width=device-width, initial-scale=1">`. CSS and any script are inline. No other files: no relative `src` or `href`.
- From outside, load only fonts: a Google Fonts stylesheet (`fonts.googleapis.com`, which pulls from `fonts.gstatic.com`). Script or style libraries would have to come from cdnjs.cloudflare.com, cdn.jsdelivr.net/npm or unpkg.com, but a /how page needs none.
- No remote images of any kind. Pictures are inline SVG; anything else is a `data:` URI.
- No Mermaid, DOT or any diagram library: nothing on the host renders them, and they show as plain text.
- The frame blocks `alert`, `confirm`, `prompt`, `print`, `window.open`, `<a download>`, and `<iframe>`/`<object>`/`<embed>`. Use none. Plain `<a href>` links to other sites are fine.
- Script is optional. If you use one, put it last in `<body>`, keep fixed text in the HTML, and make the page read fully without it.

## Theme

The viewer sets `data-theme="light"`, `data-theme="dark"`, or nothing on `<html>`; nothing means follow the system. All three must read well. Do not build a theme switch.

```css
:root{color-scheme:light dark;--bg:light-dark(#ffffff,#1a1a19);--ink:light-dark(#111111,#f2f2ee);--concrete:light-dark(#d8d8d4,#3b3b38)}
:root[data-theme=light]{color-scheme:light}
:root[data-theme=dark]{color-scheme:dark}
```

## Narrow screens

Nothing may widen a 360px screen.

- `*{box-sizing:border-box;min-width:0}`, `body{overflow-x:clip}`, `code{overflow-wrap:anywhere}`, `pre{overflow-x:auto}`.
- Grids use `minmax(0,1fr)` tracks and collapse to one column below about 600px.
- SVGs scale by `viewBox` with `width:100%;height:auto`, never a fixed pixel width. If an LR graph's labels would shrink below about 9px at 360px, wrap the SVG in `<div class="scroll">` (`overflow-x:auto`) and give the SVG a `min-width`, so the figure scrolls and the page does not.

## Diagrams

Draw every graph in graphs.json by hand as inline SVG. graphs.json is the structure: one SVG per graph, exactly its nodes and edges, nothing added, nothing dropped. The checker compares them.

```html
<figure data-graph="GRAPH_ID">
  <svg viewBox="0 0 W H" role="img" aria-label="CAPTION">
    <defs><marker id="GRAPH_ID-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0L10,5L0,10z" fill="currentColor"/></marker></defs>
    <g data-node="NODE_ID"><rect .../><text ...>LABEL</text><text ...>SUB</text></g>
    <g data-edge="FROM_ID->TO_ID"><path ... marker-end="url(#GRAPH_ID-arrow)"/><text ...>EDGE LABEL</text></g>
  </svg>
  <figcaption>CAPTION</figcaption>
</figure>
```

- `aria-label` and `<figcaption>` both carry the graph's `caption`, word for word.
- Each node is a `<g data-node="ID">` holding its shape and its `label` text (and `sub`, smaller, on a second line). Each edge is a `<g data-edge="FROM->TO">` holding its line and its `label` text. Two edges between the same pair get two such groups.
- Marker, gradient and pattern ids start with the graph id, so they stay unique when several SVGs share the page. Refer only to ids inside the same SVG.
- No `<style>`, `<script>` or `<foreignObject>` inside the SVG: style it from the page's CSS, and use `currentColor` for strokes, text and arrowheads so both themes work.
- Direction: `LR` reads left to right, `TB` top to bottom. Align boxes to a grid with even gaps; route edges so no line crosses a label; give every label its own clear space. Text 11–13px at the drawn scale.
- Groups are a thin rectangle in the concrete tone around their nodes, with the group label in its top-left corner.
- Kinds: `internal` square-cornered box; `process` rounded box; `store` a cylinder (or a box with a double top rule); `external` a dashed outline.
- The node with `emphasis: true` is filled safety yellow `#ffe600` with `#111` text in both themes. Yellow appears nowhere else on the page.

## Style: Architect monograph

Default for technical subjects. If the user named a style, use theirs.

- Type: Hanken Grotesk (400, 500, 700) from Google Fonts, with `system-ui, sans-serif` fallback. Four sizes: title 40–52px/1.05 weight 700 with `text-wrap:balance`; section heads 24–28px; body 16–17px/1.55; small 13px for captions and code. Body lines under about 70 characters.
- Colour: white ground `#ffffff` and near-black ink `#111` by day; `#1a1a19` ground and `#f2f2ee` ink at night. Concrete grey `#d8d8d4` (night `#3b3b38`) for rules, group outlines, code backgrounds and table lines. Safety yellow only on the emphasis node.
- Layout: like a monograph plate — generous margins, a single reading column up to about 760px for prose, figures allowed wider (up to about 1100px), thin 1px rules between sections. The first screen holds the title, the overview and the first diagram.
- Leave out: shadows, gradients, rounded cards, coloured accent bars, emoji, all-caps or monospace eyebrow labels, numbered 01/02/03 sections, a "back to top" button, a theme switch.

Keep the file around 300–450 lines; spend them on the content and the diagrams.
