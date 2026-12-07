"""Tests for graph_to_mermaid.py. Run: python3 -m unittest discover -s skills/how/scripts"""

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import graph_to_mermaid as g2m  # noqa: E402

GOOD = [{
    "id": "export-flow",
    "title": "Export flow",
    "caption": "Menu command to file on disk.",
    "direction": "LR",
    "groups": [{"id": "app", "label": "App"}],
    "nodes": [
        {"id": "menu", "label": "ExportCommands", "sub": "menu", "group": "app"},
        {"id": "exp", "label": "DocumentExport", "group": "app", "kind": "process", "emphasis": True},
        {"id": "disk", "label": "File on disk", "kind": "store"},
        {"id": "end", "label": "Viewer \"quoted\" <b>", "kind": "external"},
    ],
    "edges": [
        {"from": "menu", "to": "exp", "label": "exportHTML()"},
        {"from": "exp", "to": "disk", "label": "atomic write"},
        {"from": "disk", "to": "end", "label": "opens"},
    ],
}]


class ValidateTests(unittest.TestCase):
    def mutate(self, fn):
        graphs = copy.deepcopy(GOOD)
        fn(graphs[0])
        return g2m.validate(graphs)

    def test_good(self):
        self.assertEqual(g2m.validate(GOOD), [])

    def test_edge_endpoint_missing(self):
        errs = self.mutate(lambda g: g["edges"].append({"from": "menu", "to": "ghost", "label": "x"}))
        self.assertEqual(len(errs), 1)
        self.assertIn("'ghost' is not a node id", errs[0])

    def test_edge_label_required(self):
        errs = self.mutate(lambda g: g["edges"][0].update(label="  "))
        self.assertIn("every edge needs a non-empty label", errs[0])
        errs = self.mutate(lambda g: g["edges"][1].pop("label"))
        self.assertIn("every edge needs a non-empty label", errs[0])

    def test_duplicate_ids(self):
        errs = self.mutate(lambda g: g["nodes"].append({"id": "menu", "label": "again"}))
        self.assertIn("duplicate node id", errs[0])
        errs = g2m.validate(copy.deepcopy(GOOD) + copy.deepcopy(GOOD))
        self.assertIn("duplicate graph id", errs[0])
        errs = self.mutate(lambda g: g["groups"].append({"id": "app", "label": "dup"}))
        self.assertIn("duplicate group id", errs[0])

    def test_unknown_group_kind_key_direction(self):
        errs = self.mutate(lambda g: g["nodes"][0].update(group="nope"))
        self.assertIn("not declared in groups", errs[0])
        errs = self.mutate(lambda g: g["nodes"][0].update(kind="database"))
        self.assertIn("kind must be one of", errs[0])
        errs = self.mutate(lambda g: g["edges"][0].update(lable="typo"))
        self.assertIn("unknown key 'lable'", errs[0])
        errs = self.mutate(lambda g: g.update(direction="RL"))
        self.assertIn("direction", errs[0])

    def test_single_emphasis(self):
        errs = self.mutate(lambda g: g["nodes"][0].update(emphasis=True))
        self.assertIn("at most one node may have emphasis", errs[0])

    def test_node_id_must_be_mermaid_safe(self):
        errs = self.mutate(lambda g: g["nodes"][0].update(id="has-dash"))
        self.assertTrue(any("id must match" in e for e in errs))

    def test_top_level_shape(self):
        self.assertTrue(g2m.validate({"id": "x"}))
        self.assertEqual(g2m.validate([]), [])  # no diagrams is allowed


class RenderTests(unittest.TestCase):
    def test_mermaid_output(self):
        src = g2m.to_mermaid(GOOD[0])
        self.assertTrue(src.startswith("flowchart LR"))
        self.assertIn('subgraph g_app["App"]', src)
        self.assertIn('n_menu["ExportCommands<br/><small>menu</small>"]', src)
        self.assertIn('n_exp("DocumentExport")', src)
        self.assertIn('n_disk[("File on disk")]', src)
        # reserved word `end` is safe because ids are prefixed; quotes and tags are escaped
        self.assertIn('n_end[/"Viewer #quot;quoted#quot; #lt;b#gt;"/]', src)
        self.assertIn('n_menu -->|"exportHTML()"| n_exp', src)
        self.assertIn("class n_exp emphasis", src)
        # every edge appears exactly once
        self.assertEqual(src.count("-->|"), 3)

    def test_embed(self):
        md = "# T\n\nIntro.\n\n<!-- graph: export-flow -->\n\nAfter.\n"
        out, errors, warnings = g2m.embed(GOOD, md)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        self.assertIn("```mermaid\nflowchart LR", out)
        self.assertNotIn("<!-- graph:", out)
        self.assertLess(out.index("Intro."), out.index("```mermaid"))
        self.assertLess(out.index("```mermaid"), out.index("After."))

    def test_embed_unplaced_unknown_and_inline_mermaid(self):
        out, errors, warnings = g2m.embed(GOOD, "No placeholder.\n")
        self.assertEqual(errors, [])
        self.assertIn("appended at the end", warnings[0])
        self.assertIn("```mermaid", out)
        _, errors, _ = g2m.embed(GOOD, "<!-- graph: nope -->\n<!-- graph: export-flow -->\n")
        self.assertIn("unknown graph 'nope'", errors[0])
        _, errors, _ = g2m.embed(GOOD, "<!-- graph: export-flow -->\n```mermaid\nflowchart LR\n```\n")
        self.assertIn("diagrams belong in graphs.json", errors[0])


class CliTests(unittest.TestCase):
    def run_cli(self, graphs, *args):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "graphs.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(graphs, f)
            return subprocess.run([sys.executable, os.path.join(HERE, "graph_to_mermaid.py"), path] + list(args),
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)

    def test_check_ok_and_fail(self):
        p = self.run_cli(GOOD, "--check")
        self.assertEqual(p.returncode, 0)
        self.assertTrue(json.loads(p.stdout)["ok"])
        bad = copy.deepcopy(GOOD)
        bad[0]["edges"][0]["label"] = ""
        p = self.run_cli(bad, "--check")
        self.assertEqual(p.returncode, 1)
        self.assertFalse(json.loads(p.stdout)["ok"])
        p = self.run_cli(bad)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, "")

    def test_render(self):
        p = self.run_cli(GOOD)
        self.assertEqual(p.returncode, 0)
        self.assertIn("**Export flow**", p.stdout)
        self.assertIn("*Menu command to file on disk.*", p.stdout)

    def test_out_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            graphs, expl = os.path.join(tmp, "graphs.json"), os.path.join(tmp, "explanation.md")
            with open(graphs, "w", encoding="utf-8") as f:
                json.dump(GOOD, f)
            with open(expl, "w", encoding="utf-8") as f:
                f.write("Intro\n<!-- graph: export-flow -->\n")
            out = os.path.join(tmp, "sub", "answer.md")
            p = subprocess.run([sys.executable, os.path.join(HERE, "graph_to_mermaid.py"), graphs,
                                "--embed", expl, "--out", out],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual((p.returncode, p.stdout), (0, ""))
            with open(out, encoding="utf-8") as f:
                self.assertIn("```mermaid", f.read())


if __name__ == "__main__":
    unittest.main()
