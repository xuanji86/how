# graphs.json Schema

The explainer writes every diagram as data in `graphs.json`. It is the only copy of each diagram: `scripts/graph_to_mermaid.py` turns it into Mermaid for chat, and the page builder draws the same nodes and edges as SVG. Nobody adds or drops a node or an edge after this file is written.

The file is a JSON array of graphs (`[]` when no diagram helps):

```json
[
  {
    "id": "export-flow",
    "title": "From menu command to file",
    "caption": "Both exports render once, then split: HTML is written directly, PDF goes through an offscreen web view.",
    "direction": "LR",
    "groups": [
      {"id": "app", "label": "App target"},
      {"id": "core", "label": "MarkdownCore"}
    ],
    "nodes": [
      {"id": "menu", "label": "ExportCommands", "sub": "Export menu", "group": "app"},
      {"id": "export", "label": "DocumentExport", "group": "app", "kind": "process", "emphasis": true},
      {"id": "exporter", "label": "HTMLExporter", "sub": "page assembly", "group": "core"},
      {"id": "disk", "label": "File on disk", "kind": "store"},
      {"id": "webkit", "label": "WKWebView", "kind": "external"}
    ],
    "edges": [
      {"from": "menu", "to": "export", "label": "exportHTML()"},
      {"from": "export", "to": "exporter", "label": "document(body:)"},
      {"from": "export", "to": "disk", "label": "atomic write"},
      {"from": "export", "to": "webkit", "label": "print to PDF"}
    ]
  }
]
```

## Fields

Graph:

| Field | Required | Meaning |
|-------|----------|---------|
| `id` | yes | Unique across the file. Letters, digits, `_`, `-`; starts with a letter. The explanation places it with a line `<!-- graph: ID -->`. |
| `title` | yes | Short name of the diagram. |
| `caption` | yes | One or two sentences stating what the picture shows. It becomes the figure caption and the SVG's accessible label. |
| `direction` | yes | `"LR"` for flows that read left to right, `"TB"` for layered stacks. |
| `groups` | no | Boxes that enclose nodes: `{id, label}`. |
| `nodes` | yes | At least one. |
| `edges` | yes | May be empty. |

Node: `id` (unique in the graph, letters/digits/`_`, starts with a letter, not a group id), `label` (the name on the box: the real type, function or service name), optional `sub` (a second, smaller line), optional `group` (a declared group id), optional `kind`, optional `emphasis`.

- `kind`: `"internal"` (default, code in this repo), `"process"` (a function or step), `"store"` (database, file, cache, queue), `"external"` (outside the repo: OS, library, remote service).
- `emphasis: true` marks the one node the explanation hinges on. At most one per graph. Pages give it the only accent colour.

Edge: `from` and `to` are node ids of the same graph, and `label` is required and non-empty — say what moves or happens (`"writes"`, `"invalidates"`, `"exportHTML()"`), not "uses". An unlabeled arrow is rejected.

Unknown keys are errors, so a typo such as `"lable"` fails the check instead of silently dropping the label.

## Check

```bash
python3 scripts/graph_to_mermaid.py graphs.json --check
```

Exit 0 means valid. The JSON report's `errors` list names each problem with its graph, node or edge.
