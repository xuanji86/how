#!/usr/bin/env python3
"""Check a /how page (page/index.html) against the hosting rules and graphs.json.

Usage:
    python3 check_page.py page/index.html --graphs graphs.json

Prints a JSON report on stdout and a human summary on stderr.
Exit code: 0 = no errors (warnings allowed), 1 = errors, 2 = bad usage.

Checks (see references/page-prompt.md for the rules they enforce):
  - starts with <!DOCTYPE html>; has <title> and a width=device-width viewport meta
  - loads nothing from outside except Google Fonts and a few CDNs; no remote
    images, no relative files (the page is a single file)
  - no Mermaid (nothing on the host renders it)
  - no alert/confirm/prompt/print/window.open or <a download> (sandboxed frame)
  - CSS handles data-theme="light"/"dark" and sets color-scheme
  - every non-decorative <svg>: role="img", aria-label equal to its <figcaption>,
    a viewBox, no <script>/<style>/<foreignObject>, ids unique in the document
    (markers!), url(#id)/href="#id" pointing inside the same svg
  - graphs.json is the single source: each graph has exactly one
    <svg data-graph="ID">; inside it the data-node / data-edge elements match
    the JSON's nodes and edges exactly, and carry their labels as text
"""

import argparse
import json
import os
import re
import sys
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urlsplit

from graph_to_mermaid import validate as validate_graphs

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "source", "track", "wbr", "param"}

# (host, path prefix) a page may load from. Mirrors the claude.ai artifact CSP,
# narrowed to what a /how page needs (fonts, stylesheets, the odd library).
ALLOWED_ORIGINS = [
    ("fonts.googleapis.com", "/"),
    ("fonts.gstatic.com", "/"),
    ("cdnjs.cloudflare.com", "/"),
    ("cdn.jsdelivr.net", "/npm/"),
    ("unpkg.com", "/"),
]
# Elements whose URLs are images/media: only data: and blob: load on the host.
MEDIA_TAGS = {"img", "image", "video", "audio", "source", "track", "picture", "input"}
URL_ATTRS = {"src", "href", "xlink:href", "poster", "data", "srcset", "action", "background"}

SANDBOX_JS = [
    (re.compile(r"(?<![\w$.])(alert|confirm|prompt|print)\s*\("), "calls %s(), which the sandboxed frame blocks"),
    (re.compile(r"\bwindow\s*\.\s*(alert|confirm|prompt|print|open)\s*\("), "calls window.%s(), which the sandboxed frame blocks"),
]
CSS_URL_RE = re.compile(r"url\(\s*(['\"]?)(.*?)\1\s*\)", re.IGNORECASE)
CSS_IMPORT_RE = re.compile(r"@import\s+(?:url\()?\s*['\"]([^'\"]+)['\"]", re.IGNORECASE)
FRAG_REF_RE = re.compile(r"url\(\s*['\"]?#([^'\")\s]+)")


class Node(object):
    __slots__ = ("tag", "attrs", "children", "parent", "line")

    def __init__(self, tag, attrs, parent, line):
        self.tag = tag
        self.attrs = attrs
        self.children = []
        self.parent = parent
        self.line = line

    def iter(self):
        yield self
        for c in self.children:
            if isinstance(c, Node):
                for n in c.iter():
                    yield n

    def text(self):
        out = []
        for c in self.children:
            out.append(c.text() if isinstance(c, Node) else c)
        return "".join(out)

    def ancestor(self, tag):
        p = self.parent
        while p is not None:
            if p.tag == tag:
                return p
            p = p.parent
        return None


class TreeBuilder(HTMLParser):
    def __init__(self):
        HTMLParser.__init__(self, convert_charrefs=True)
        self.root = Node("#root", {}, None, 0)
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.stack[-1], self.getpos()[0])
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.stack[-1], self.getpos()[0])
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def norm(text):
    return " ".join(text.split())


def squash(text):
    return "".join(text.split())


def classify_url(url):
    """Return None if fine, else a reason string. `media` urls are handled by caller."""
    u = url.strip()
    if not u or u.startswith("#") or u.lower().startswith(("data:", "blob:", "javascript:void")):
        return None
    if u.startswith("//"):
        u = "https:" + u
    parts = urlsplit(u)
    if parts.scheme in ("http", "https"):
        for host, prefix in ALLOWED_ORIGINS:
            if parts.hostname == host and (parts.path or "/").startswith(prefix):
                return None
        return "loads %s, which the page's content security policy blocks" % url
    if parts.scheme in ("mailto", "tel"):
        return None
    if parts.scheme:
        return "uses a %s: URL" % parts.scheme
    return "refers to a separate file %r; the page must be a single self-contained file" % url


def check(html_text, graphs):
    problems = []

    def problem(severity, kind, message, line=None):
        problems.append({"severity": severity, "kind": kind, "line": line, "message": message})

    if not html_text.lstrip("﻿ \t\r\n").lower().startswith("<!doctype html>"):
        problem("error", "doctype", "the file must begin with <!DOCTYPE html>")

    tb = TreeBuilder()
    tb.feed(html_text)
    tb.close()
    nodes = list(tb.root.iter())

    titles = [n for n in nodes if n.tag == "title" and n.ancestor("svg") is None]
    if not titles or not norm(titles[0].text()):
        problem("error", "title", "the page needs a non-empty <title>")
    if not any(n.tag == "meta" and n.attrs.get("name", "").lower() == "viewport"
               and "width=device-width" in n.attrs.get("content", "").replace(" ", "") for n in nodes):
        problem("error", "viewport", 'add <meta name="viewport" content="width=device-width, initial-scale=1">')

    # --- what the page loads ---
    styles = [n for n in nodes if n.tag == "style"]
    css_text = "\n".join(n.text() for n in styles)
    style_attrs = "\n".join(n.attrs.get("style", "") for n in nodes)
    for n in nodes:
        is_media = n.tag in MEDIA_TAGS
        for attr in URL_ATTRS & set(n.attrs):
            if n.tag == "a" and attr == "href":
                continue  # links open outside the page; not a load
            if n.tag == "form" and attr == "action":
                continue
            values = [v.strip().split()[0] for v in n.attrs[attr].split(",") if v.strip()] \
                if attr == "srcset" else [n.attrs[attr]]
            for v in values:
                vl = v.strip().lower()
                if is_media and not (vl.startswith(("data:", "blob:", "#")) or vl == ""):
                    problem("error", "remote_image", "<%s %s=%r>: images and media must be data: URIs or inline SVG"
                            % (n.tag, attr, v), n.line)
                    continue
                reason = classify_url(v)
                if reason:
                    problem("error", "external_resource", "<%s %s>: %s" % (n.tag, attr, reason), n.line)
        if n.tag == "a" and "download" in n.attrs:
            problem("error", "sandbox", "<a download> does nothing in the sandboxed frame", n.line)
        if n.tag in ("iframe", "object", "embed"):
            problem("error", "sandbox", "<%s> of other content is refused by the host" % n.tag, n.line)
    for text in (css_text, style_attrs):
        for m in CSS_URL_RE.finditer(text):
            reason = classify_url(m.group(2))
            if reason:
                problem("error", "external_resource", "CSS url(): %s" % reason)
        for m in CSS_IMPORT_RE.finditer(text):
            reason = classify_url(m.group(1))
            if reason:
                problem("error", "external_resource", "CSS @import: %s" % reason)

    # --- mermaid and sandbox-blocked script calls ---
    scripts = [n for n in nodes if n.tag == "script"]
    for n in scripts:
        if "mermaid" in n.attrs.get("src", "").lower() or re.search(r"\bmermaid\s*\.", n.text()):
            problem("error", "mermaid", "Mermaid is loaded or called; draw inline SVG from graphs.json instead", n.line)
    for n in nodes:
        if "mermaid" in n.attrs.get("class", "").lower().split():
            problem("error", "mermaid", '<%s class="mermaid">: nothing on the host renders Mermaid' % n.tag, n.line)
    if re.search(r"```\s*mermaid", html_text, re.IGNORECASE):
        problem("error", "mermaid", "a ```mermaid block is in the page; it would show as plain text")
    js_sources = [(n.text(), n.line) for n in scripts if not n.attrs.get("src")]
    js_sources += [(v, n.line) for n in nodes for k, v in n.attrs.items() if k.startswith("on")]
    for code, line in js_sources:
        for rx, msg in SANDBOX_JS:
            for m in rx.finditer(code):
                problem("error", "sandbox", msg % m.group(1), line)

    # --- theme handling ---
    if not re.search(r"""\[\s*data-theme\s*=\s*["']?dark""", css_text):
        problem("error", "theme", 'CSS must style :root[data-theme="dark"] (the viewer may set it)')
    if not re.search(r"""\[\s*data-theme\s*=\s*["']?light""", css_text):
        problem("error", "theme", 'CSS must style :root[data-theme="light"] (the viewer may set it)')
    if "color-scheme" not in css_text:
        problem("error", "theme", "set color-scheme (light dark) so the page follows the system when data-theme is absent")

    # --- SVG figures ---
    top_svgs = [n for n in nodes if n.tag == "svg" and n.ancestor("svg") is None]
    svg_ids = Counter()
    for svg in top_svgs:
        inner = list(svg.iter())
        own_ids = set()
        for el in inner:
            if "id" in el.attrs:
                svg_ids[el.attrs["id"]] += 1
                own_ids.add(el.attrs["id"])
            if el.tag in ("script", "style", "foreignobject"):
                problem("error", "svg_content", "<%s> inside <svg>; keep SVGs to shapes and text" % el.tag, el.line)
        for el in inner:
            refs = []
            for k, v in el.attrs.items():
                refs += FRAG_REF_RE.findall(v)
                if k in ("href", "xlink:href") and v.startswith("#"):
                    refs.append(v[1:])
            for ref in refs:
                if ref not in own_ids:
                    problem("error", "svg_ref", "<%s> refers to #%s, which is not defined inside the same <svg>"
                            % (el.tag, ref), el.line)
        if svg.attrs.get("aria-hidden") == "true":
            continue
        label = norm(svg.attrs.get("aria-label", ""))
        if svg.attrs.get("role") != "img":
            problem("error", "svg_a11y", '<svg> needs role="img" (or aria-hidden="true" if decorative)', svg.line)
        if not label:
            problem("error", "svg_a11y", "<svg> needs an aria-label stating what the figure shows", svg.line)
        if not svg.attrs.get("viewbox"):
            problem("error", "svg_viewbox", "<svg> needs a viewBox so it scales to narrow screens", svg.line)
        width = svg.attrs.get("width", "").strip()
        if re.match(r"^\d+(\.\d+)?(px)?$", width) and float(re.sub("px$", "", width)) > 360:
            problem("warning", "svg_width", "<svg width=%s> is wider than a 360px screen; size it with CSS" % width, svg.line)
        figure = svg.ancestor("figure")
        caption = None
        if figure is not None:
            caps = [c for c in figure.iter() if c.tag == "figcaption" and c.ancestor("svg") is None]
            caption = norm(caps[0].text()) if caps else None
        if figure is None or caption is None:
            problem("error", "svg_figure", "<svg> must sit in a <figure> with a <figcaption>", svg.line)
        elif label and caption != label:
            problem("error", "svg_caption", "aria-label %r differs from figcaption %r" % (label, caption), svg.line)
    for ident, count in sorted(svg_ids.items()):
        if count > 1:
            problem("error", "duplicate_id", "id %r is defined %d times across SVGs; marker and gradient ids must be "
                    "unique in the whole page or arrows resolve to the wrong <svg>" % (ident, count))

    # --- graphs.json is the single source of the diagrams ---
    def graph_id_of(svg):
        if svg.attrs.get("data-graph"):
            return svg.attrs["data-graph"]
        fig = svg.ancestor("figure")
        return fig.attrs.get("data-graph") if fig is not None else None

    by_graph = {}
    for svg in top_svgs:
        if svg.attrs.get("aria-hidden") == "true":
            continue
        gid = graph_id_of(svg)
        if not gid:
            problem("error", "svg_unsourced", '<svg> has no data-graph="ID"; every diagram must come from graphs.json',
                    svg.line)
            continue
        by_graph.setdefault(gid, []).append(svg)
    known = {g["id"] for g in graphs}
    for gid in sorted(set(by_graph) - known):
        problem("error", "svg_unsourced", 'data-graph="%s" is not a graph in graphs.json' % gid)
    for g in graphs:
        svgs = by_graph.get(g["id"], [])
        if len(svgs) != 1:
            problem("error", "graph_missing" if not svgs else "graph_duplicated",
                    'graph %r must be drawn exactly once as <svg data-graph="%s"> (found %d)'
                    % (g["id"], g["id"], len(svgs)))
            continue
        svg = svgs[0]
        els = list(svg.iter())
        node_els = {}
        for el in els:
            if "data-node" in el.attrs:
                node_els.setdefault(el.attrs["data-node"], []).append(el)
        want_nodes = {n["id"]: n for n in g["nodes"]}
        for nid in sorted(set(want_nodes) - set(node_els)):
            problem("error", "node_missing", 'graph %r: node %r has no element with data-node="%s"' % (g["id"], nid, nid))
        for nid in sorted(set(node_els) - set(want_nodes)):
            problem("error", "node_extra", 'graph %r: data-node="%s" is not in graphs.json; do not add nodes'
                    % (g["id"], nid))
        for nid, n in want_nodes.items():
            if nid not in node_els:
                continue
            text = squash("".join(e.text() for e in node_els[nid]))
            if squash(n["label"]) not in text:
                problem("error", "node_label", "graph %r: node %r does not show its label %r" % (g["id"], nid, n["label"]))
            if n.get("sub") and squash(n["sub"]) not in text:
                problem("warning", "node_sub", "graph %r: node %r does not show its sub-label %r" % (g["id"], nid, n["sub"]))

        edge_els = {}
        for el in els:
            if "data-edge" in el.attrs:
                key = squash(el.attrs["data-edge"]).replace("→", "->")
                edge_els.setdefault(key, []).append(el)
        want_edges = Counter("%s->%s" % (e["from"], e["to"]) for e in g["edges"])
        have_edges = Counter({k: len(v) for k, v in edge_els.items()})
        for key in sorted(set(want_edges) | set(have_edges)):
            w, h = want_edges.get(key, 0), have_edges.get(key, 0)
            if h < w:
                problem("error", "edge_missing", 'graph %r: edge %s needs %d element(s) with data-edge="%s" (found %d)'
                        % (g["id"], key, w, key, h))
            elif h > w:
                problem("error", "edge_extra", 'graph %r: %d data-edge="%s" element(s) but graphs.json has %d; do not add edges'
                        % (g["id"], h, key, w))
        for e in g["edges"]:
            key = "%s->%s" % (e["from"], e["to"])
            texts = [squash(el.text()) for el in edge_els.get(key, [])]
            if texts and not any(squash(e["label"]) in t for t in texts):
                problem("error", "edge_label", "graph %r: edge %s does not show its label %r" % (g["id"], key, e["label"]))

    errors = sum(1 for p in problems if p["severity"] == "error")
    return {
        "ok": errors == 0,
        "counts": {"errors": errors, "warnings": len(problems) - errors,
                   "svgs": len(top_svgs), "graphs": len(graphs)},
        "problems": problems,
    }


def summary(report):
    c = report["counts"]
    out = ["page: %d error(s), %d warning(s); %d svg(s), %d graph(s)"
           % (c["errors"], c["warnings"], c["svgs"], c["graphs"])]
    for p in report["problems"]:
        where = " (line %d)" % p["line"] if p.get("line") else ""
        out.append("- %s %s%s: %s" % (p["severity"].upper(), p["kind"], where, p["message"]))
    return "\n".join(out)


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
    ap.add_argument("page")
    ap.add_argument("--graphs", required=True, help="graphs.json the page was drawn from")
    ap.add_argument("--out", help="write the report to this file instead of stdout")
    args = ap.parse_args(argv)
    try:
        with open(args.page, encoding="utf-8") as f:
            html_text = f.read()
        with open(args.graphs, encoding="utf-8") as f:
            graphs = json.load(f)
    except (OSError, ValueError) as exc:
        print("cannot read input: %s" % exc, file=sys.stderr)
        return 2
    graph_errors = validate_graphs(graphs)
    if graph_errors:
        print("graphs.json is not valid (fix it before drawing the page):", file=sys.stderr)
        for e in graph_errors:
            print("- ERROR %s" % e, file=sys.stderr)
        return 2
    report = check(html_text, graphs)
    emit(json.dumps(report, ensure_ascii=False, indent=2) + "\n", args.out)
    print(summary(report), file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
