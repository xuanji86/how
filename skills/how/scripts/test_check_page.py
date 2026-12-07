"""Tests for check_page.py. Run: python3 -m unittest discover -s skills/how/scripts"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_page  # noqa: E402

GRAPHS = [{
    "id": "flow",
    "title": "Flow",
    "caption": "Menu to disk.",
    "direction": "LR",
    "groups": [],
    "nodes": [
        {"id": "menu", "label": "Export menu", "sub": "ExportCommands"},
        {"id": "exp", "label": "DocumentExport", "emphasis": True},
        {"id": "disk", "label": "File", "kind": "store"},
    ],
    "edges": [
        {"from": "menu", "to": "exp", "label": "exportHTML()"},
        {"from": "exp", "to": "disk", "label": "atomic write"},
    ],
}]

SVG = """<figure data-graph="flow">
<svg viewBox="0 0 600 160" role="img" aria-label="Menu to disk.">
  <defs><marker id="flow-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,0L10,5L0,10z" fill="currentColor"/></marker></defs>
  <g data-node="menu"><rect x="10" y="40" width="140" height="60"/><text x="80" y="66">Export menu</text><text x="80" y="84">ExportCommands</text></g>
  <g data-node="exp"><rect x="230" y="40" width="140" height="60" fill="#ffe600"/><text x="300" y="75">Document<tspan>Export</tspan></text></g>
  <g data-node="disk"><rect x="450" y="40" width="140" height="60"/><text x="520" y="75">File</text></g>
  <g data-edge="menu->exp"><path d="M150,70H228" stroke="currentColor" marker-end="url(#flow-arrow)"/><text x="190" y="60">exportHTML()</text></g>
  <g data-edge="exp->disk"><path d="M370,70H448" stroke="currentColor" marker-end="url(#flow-arrow)"/><text x="410" y="60">atomic write</text></g>
</svg>
<figcaption>Menu to disk.</figcaption>
</figure>"""

PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Export flow</title>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Hanken+Grotesk:wght@400;700&display=swap">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#1a1a19)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
body{background:var(--bg) url("data:image/png;base64,AAAA")}
</style></head><body>
<h1>Export</h1><p>See <a href="https://example.com">docs</a>.</p>
<img src="data:image/png;base64,AAAA" alt="">
%s
<svg aria-hidden="true" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>
</body></html>
""" % SVG


def kinds(report):
    return sorted(p["kind"] for p in report["problems"] if p["severity"] == "error")


class PageTests(unittest.TestCase):
    def test_good_page(self):
        r = check_page.check(PAGE, GRAPHS)
        self.assertEqual(r["problems"], [])
        self.assertTrue(r["ok"])

    def test_doctype_title_viewport(self):
        page = PAGE.replace("<!DOCTYPE html>", "").replace("<title>Export flow</title>", "") \
            .replace('<meta name="viewport" content="width=device-width, initial-scale=1">', "")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["doctype", "title", "viewport"])

    def test_external_resources(self):
        page = PAGE.replace("</head>", '<script src="https://evil.example.com/x.js"></script>'
                                        '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/x/y.css">'
                                        '<link rel="stylesheet" href="site.css"></head>')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["external_resource"] * 3)
        page = PAGE.replace("</head>", '<script src="https://cdnjs.cloudflare.com/ajax/libs/x/1.0/x.min.js"></script></head>')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), [])

    def test_remote_image_and_css_url(self):
        page = PAGE.replace('<img src="data:image/png;base64,AAAA" alt="">',
                            '<img src="https://fonts.gstatic.com/a.png" alt="">')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["remote_image"])
        page = PAGE.replace('url("data:image/png;base64,AAAA")', 'url(https://example.com/bg.png)')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["external_resource"])

    def test_mermaid(self):
        page = PAGE.replace("</body>", '<pre class="mermaid">flowchart LR</pre>'
                                       '<script>mermaid.initialize({})</script></body>')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["mermaid", "mermaid"])
        # mentioning Mermaid in prose is fine
        page = PAGE.replace("<h1>Export</h1>", "<h1>Export</h1><p>The app injects Mermaid at print time.</p>")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), [])

    def test_sandbox(self):
        page = PAGE.replace("</body>", '<button onclick="window.print()">P</button>'
                                       '<a href="#" download>d</a><script>alert("x")</script></body>')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["sandbox", "sandbox", "sandbox"])

    def test_theme(self):
        page = PAGE.replace(":root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}", "")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["theme", "theme"])

    def test_svg_a11y_caption_viewbox(self):
        page = PAGE.replace('role="img" aria-label="Menu to disk."', 'aria-label="Something else"')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["svg_a11y", "svg_caption"])
        page = PAGE.replace('<svg viewBox="0 0 600 160"', "<svg")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["svg_viewbox"])
        page = PAGE.replace("<figcaption>Menu to disk.</figcaption>", "")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["svg_figure"])

    def test_duplicate_marker_ids_and_dangling_refs(self):
        second = SVG.replace('data-graph="flow"', 'data-graph="flow2"')
        graphs = GRAPHS + [dict(GRAPHS[0], id="flow2")]
        page = PAGE.replace("</body>", second + "</body>")
        self.assertEqual(kinds(check_page.check(page, graphs)), ["duplicate_id"])
        page = PAGE.replace('marker-end="url(#flow-arrow)"/><text x="410"', 'marker-end="url(#nope)"/><text x="410"')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["svg_ref"])

    def test_style_inside_svg(self):
        page = PAGE.replace("<defs>", "<style>text{font:12px}</style><defs>")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["svg_content"])

    def test_graph_structure_must_match_json(self):
        # missing node, extra edge, wrong labels
        page = PAGE.replace('<g data-node="disk"><rect x="450" y="40" width="140" height="60"/><text x="520" y="75">File</text></g>', "")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["node_missing"])
        page = PAGE.replace("</svg>\n<figcaption>", '<g data-edge="disk->menu"><path d="M0,0"/><text>back</text></g></svg>\n<figcaption>')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["edge_extra"])
        page = PAGE.replace(">atomic write<", ">writes<").replace(">Export menu<", ">Menu<")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["edge_label", "node_label"])
        page = PAGE.replace('<g data-node="menu">', '<g data-node="ghost"><text>x</text></g><g data-node="menu">')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["node_extra"])

    def test_graph_must_be_drawn_once_and_unsourced_svgs_rejected(self):
        page = PAGE.replace('data-graph="flow"', 'data-graph="other"')
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["graph_missing", "svg_unsourced"])
        page = PAGE.replace(' data-graph="flow"', "")
        self.assertEqual(kinds(check_page.check(page, GRAPHS)), ["graph_missing", "svg_unsourced"])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            page, graphs = os.path.join(tmp, "index.html"), os.path.join(tmp, "graphs.json")
            with open(page, "w", encoding="utf-8") as f:
                f.write(PAGE)
            with open(graphs, "w", encoding="utf-8") as f:
                json.dump(GRAPHS, f)
            cmd = [sys.executable, os.path.join(HERE, "check_page.py"), page, "--graphs", graphs]
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertTrue(json.loads(p.stdout)["ok"])
            out = os.path.join(tmp, "page", "check.json")
            p = subprocess.run(cmd + ["--out", out], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               universal_newlines=True)
            self.assertEqual((p.returncode, p.stdout), (0, ""))
            with open(out, encoding="utf-8") as f:
                self.assertTrue(json.load(f)["ok"])
            with open(page, "w", encoding="utf-8") as f:
                f.write(PAGE.replace("<!DOCTYPE html>", ""))
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(p.returncode, 1)
            self.assertIn("doctype", p.stderr)
            with open(graphs, "w", encoding="utf-8") as f:
                json.dump([{"id": "flow"}], f)
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(p.returncode, 2)


if __name__ == "__main__":
    unittest.main()
