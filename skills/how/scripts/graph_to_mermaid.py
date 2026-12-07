#!/usr/bin/env python3
"""Validate a /how graphs.json and render it as Mermaid for chat.

Usage:
    python3 graph_to_mermaid.py GRAPHS.json --check
        Validate only. JSON report on stdout, summary on stderr.
    python3 graph_to_mermaid.py GRAPHS.json
        Print every graph as a Markdown section with a ```mermaid block.
    python3 graph_to_mermaid.py GRAPHS.json --embed EXPLANATION.md
        Print EXPLANATION.md with each `<!-- graph: ID -->` line replaced by
        that graph's Mermaid block. Graphs never placed are appended at the end.

Exit code: 0 ok, 1 validation errors, 2 bad usage / unreadable input.
The schema is documented in references/graphs-schema.md.
"""

import argparse
import json
import os
import re
import sys

DIRECTIONS = {"LR", "TB"}
KINDS = {"internal", "external", "store", "process"}
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")      # graph ids
NODE_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")   # node/group ids become Mermaid ids
GRAPH_KEYS = {"id", "title", "caption", "direction", "groups", "nodes", "edges"}
GROUP_KEYS = {"id", "label"}
NODE_KEYS = {"id", "label", "sub", "group", "kind", "emphasis"}
EDGE_KEYS = {"from", "to", "label"}
PLACEHOLDER_RE = re.compile(r"^\s*<!--\s*graph:\s*([A-Za-z0-9_-]+)\s*-->\s*$")
MERMAID_FENCE_RE = re.compile(r"^\s*(```|~~~)\s*mermaid\b", re.IGNORECASE)


def _nonempty_str(v):
    return isinstance(v, str) and v.strip() != ""


def validate(graphs):
    """Return a list of error strings; empty means valid."""
    errors = []
    if not isinstance(graphs, list):
        return ["top level must be a JSON array of graphs"]
    graph_ids = set()
    for gi, g in enumerate(graphs):
        where = "graphs[%d]" % gi
        if not isinstance(g, dict):
            errors.append("%s: must be an object" % where)
            continue
        gid = g.get("id")
        if _nonempty_str(gid):
            where = "graph %r" % gid
        for k in sorted(set(g) - GRAPH_KEYS):
            errors.append("%s: unknown key %r" % (where, k))
        if not (isinstance(gid, str) and ID_RE.match(gid)):
            errors.append("%s: id must match %s" % (where, ID_RE.pattern))
        elif gid in graph_ids:
            errors.append("%s: duplicate graph id" % where)
        else:
            graph_ids.add(gid)
        for k in ("title", "caption"):
            if not _nonempty_str(g.get(k)):
                errors.append("%s: %s must be a non-empty string" % (where, k))
        if g.get("direction") not in DIRECTIONS:
            errors.append("%s: direction must be \"LR\" or \"TB\"" % where)

        group_ids = set()
        groups = g.get("groups", [])
        if not isinstance(groups, list):
            errors.append("%s: groups must be an array" % where)
            groups = []
        for i, grp in enumerate(groups):
            gw = "%s groups[%d]" % (where, i)
            if not isinstance(grp, dict):
                errors.append("%s: must be an object" % gw)
                continue
            for k in sorted(set(grp) - GROUP_KEYS):
                errors.append("%s: unknown key %r" % (gw, k))
            grid = grp.get("id")
            if not (isinstance(grid, str) and NODE_ID_RE.match(grid)):
                errors.append("%s: id must match %s" % (gw, NODE_ID_RE.pattern))
            elif grid in group_ids:
                errors.append("%s: duplicate group id %r" % (gw, grid))
            else:
                group_ids.add(grid)
            if not _nonempty_str(grp.get("label")):
                errors.append("%s: label must be a non-empty string" % gw)

        node_ids = set()
        nodes = g.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            errors.append("%s: nodes must be a non-empty array" % where)
            nodes = []
        emphasized = []
        for i, n in enumerate(nodes):
            nw = "%s nodes[%d]" % (where, i)
            if not isinstance(n, dict):
                errors.append("%s: must be an object" % nw)
                continue
            for k in sorted(set(n) - NODE_KEYS):
                errors.append("%s: unknown key %r" % (nw, k))
            nid = n.get("id")
            if not (isinstance(nid, str) and NODE_ID_RE.match(nid)):
                errors.append("%s: id must match %s" % (nw, NODE_ID_RE.pattern))
            elif nid in node_ids:
                errors.append("%s: duplicate node id %r" % (nw, nid))
            elif nid in group_ids:
                errors.append("%s: node id %r collides with a group id" % (nw, nid))
            else:
                node_ids.add(nid)
            if not _nonempty_str(n.get("label")):
                errors.append("%s: label must be a non-empty string" % nw)
            if "sub" in n and not _nonempty_str(n["sub"]):
                errors.append("%s: sub, when present, must be a non-empty string" % nw)
            if "group" in n and n["group"] not in group_ids:
                errors.append("%s: group %r is not declared in groups" % (nw, n["group"]))
            if "kind" in n and n["kind"] not in KINDS:
                errors.append("%s: kind must be one of %s" % (nw, ", ".join(sorted(KINDS))))
            if "emphasis" in n:
                if not isinstance(n["emphasis"], bool):
                    errors.append("%s: emphasis must be true or false" % nw)
                elif n["emphasis"]:
                    emphasized.append(nid)
        if len(emphasized) > 1:
            errors.append("%s: at most one node may have emphasis=true (got %s)" % (where, ", ".join(map(str, emphasized))))

        edges = g.get("edges")
        if not isinstance(edges, list):
            errors.append("%s: edges must be an array" % where)
            edges = []
        for i, e in enumerate(edges):
            ew = "%s edges[%d]" % (where, i)
            if not isinstance(e, dict):
                errors.append("%s: must be an object" % ew)
                continue
            for k in sorted(set(e) - EDGE_KEYS):
                errors.append("%s: unknown key %r" % (ew, k))
            for end in ("from", "to"):
                if e.get(end) not in node_ids:
                    errors.append("%s: %s %r is not a node id of this graph" % (ew, end, e.get(end)))
            if not _nonempty_str(e.get("label")):
                errors.append("%s (%s -> %s): every edge needs a non-empty label" % (ew, e.get("from"), e.get("to")))
    return errors


def _esc(text):
    # Mermaid entity codes; must not leave a bare '"' inside a quoted label.
    return (text.replace("#", "#35;").replace("&", "#amp;").replace('"', "#quot;")
            .replace("<", "#lt;").replace(">", "#gt;"))


def _shape(kind, label):
    if kind == "store":
        return '[("%s")]' % label
    if kind == "process":
        return '("%s")' % label
    if kind == "external":
        return '[/"%s"/]' % label
    return '["%s"]' % label


def to_mermaid(graph):
    """Mermaid flowchart source for one validated graph. Ids are prefixed so
    words Mermaid reserves (end, graph, ...) are safe as node ids."""
    lines = ["flowchart %s" % graph["direction"]]

    def node_line(n, indent):
        label = _esc(n["label"])
        if n.get("sub"):
            label += "<br/><small>%s</small>" % _esc(n["sub"])
        return "%sn_%s%s" % (indent, n["id"], _shape(n.get("kind", "internal"), label))

    grouped = {}
    for n in graph["nodes"]:
        grouped.setdefault(n.get("group"), []).append(n)
    for grp in graph.get("groups", []):
        members = grouped.get(grp["id"], [])
        lines.append('  subgraph g_%s["%s"]' % (grp["id"], _esc(grp["label"])))
        for n in members:
            lines.append(node_line(n, "    "))
        lines.append("  end")
    for n in grouped.get(None, []):
        lines.append(node_line(n, "  "))
    for e in graph["edges"]:
        lines.append('  n_%s -->|"%s"| n_%s' % (e["from"], _esc(e["label"]), e["to"]))
    emph = [n["id"] for n in graph["nodes"] if n.get("emphasis")]
    if emph:
        lines.append("  classDef emphasis fill:#ffe600,stroke:#111,color:#111,stroke-width:2px")
        lines.append("  class n_%s emphasis" % emph[0])
    return "\n".join(lines)


def graph_block(graph):
    return "**%s**\n\n```mermaid\n%s\n```\n\n*%s*" % (graph["title"], to_mermaid(graph), graph["caption"])


def embed(graphs, explanation_text):
    """Return (markdown, errors, warnings)."""
    by_id = {g["id"]: g for g in graphs}
    used = []
    out = []
    errors = []
    in_fence = False
    for no, line in enumerate(explanation_text.splitlines(), 1):
        if MERMAID_FENCE_RE.match(line) and not in_fence:
            errors.append("explanation line %d: ```mermaid block found; diagrams belong in graphs.json "
                          "(place them with <!-- graph: ID -->)" % no)
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
        m = None if in_fence else PLACEHOLDER_RE.match(line)
        if m:
            gid = m.group(1)
            if gid not in by_id:
                errors.append("explanation line %d: placeholder names unknown graph %r" % (no, gid))
                out.append(line)
                continue
            if gid in used:
                errors.append("explanation line %d: graph %r placed twice" % (no, gid))
            used.append(gid)
            out.append(graph_block(by_id[gid]))
        else:
            out.append(line)
    warnings = []
    missing = [g for g in graphs if g["id"] not in used]
    for g in missing:
        warnings.append("graph %r has no <!-- graph: %s --> placeholder; appended at the end" % (g["id"], g["id"]))
        out.extend(["", graph_block(g)])
    return "\n".join(out) + "\n", errors, warnings


def emit(text, out):
    """Write the report to --out (creating its folder) or to stdout."""
    if not out:
        sys.stdout.write(text)
        return
    folder = os.path.dirname(os.path.abspath(out))
    os.makedirs(folder, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0], allow_abbrev=False)
    ap.add_argument("graphs")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--embed", metavar="EXPLANATION_MD")
    ap.add_argument("--out", help="write the report to this file instead of stdout")
    args = ap.parse_args(argv)
    try:
        with open(args.graphs, encoding="utf-8") as f:
            graphs = json.load(f)
    except (OSError, ValueError) as exc:
        if args.check:
            emit(json.dumps({"ok": False, "errors": ["cannot read graphs.json: %s" % exc]}, indent=2) + "\n", args.out)
        print("cannot read graphs.json: %s" % exc, file=sys.stderr)
        return 2 if not args.check else 1
    errors = validate(graphs)
    if args.check:
        emit(json.dumps({"ok": not errors, "graphs": len(graphs) if isinstance(graphs, list) else 0,
                         "errors": errors}, ensure_ascii=False, indent=2) + "\n", args.out)
        print("graphs: %s" % ("ok" if not errors else "%d error(s)" % len(errors)), file=sys.stderr)
        for e in errors:
            print("- ERROR %s" % e, file=sys.stderr)
        return 0 if not errors else 1
    if errors:
        for e in errors:
            print("- ERROR %s" % e, file=sys.stderr)
        return 1
    if args.embed:
        try:
            with open(args.embed, encoding="utf-8") as f:
                text = f.read()
        except OSError as exc:
            print("cannot read explanation: %s" % exc, file=sys.stderr)
            return 2
        md, emb_errors, warnings = embed(graphs, text)
        for w in warnings:
            print("- WARNING %s" % w, file=sys.stderr)
        for e in emb_errors:
            print("- ERROR %s" % e, file=sys.stderr)
        emit(md, args.out)
        return 1 if emb_errors else 0
    emit("\n\n".join(graph_block(g) for g in graphs) + "\n", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
