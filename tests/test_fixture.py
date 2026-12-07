"""Run every checker against tests/fixtures/run-sample and compare with the
expected outputs. Run: python3 -m unittest discover -s tests

The fixture is a trimmed /how run (explorer report, explanation.md,
graphs.json, page/index.html) over a tiny synthetic repo in repo/.
To accept new outputs after an intended change:
    HOW_UPDATE_EXPECTED=1 python3 -m unittest discover -s tests
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "tests", "fixtures", "run-sample")
EXPECTED = os.path.join(FIX, "expected")
SCRIPTS = os.path.join(ROOT, "skills", "how", "scripts")
UPDATE = os.environ.get("HOW_UPDATE_EXPECTED") == "1"
UNSTABLE_KEYS = ("document", "repo")  # absolute paths differ per checkout


def normalize(name, text):
    if not name.endswith(".json"):
        return text
    data = json.loads(text)
    if isinstance(data, dict):
        for k in UNSTABLE_KEYS:
            data.pop(k, None)
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


class FixtureTests(unittest.TestCase):
    def run_script(self, script, *args):
        out = os.path.join(self.tmp.name, "out")
        p = subprocess.run([sys.executable, os.path.join(SCRIPTS, script)] + list(args) + ["--out", out],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        with open(out, encoding="utf-8") as f:
            return p.returncode, f.read()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def expect(self, name, code, text, want_code):
        self.assertEqual(code, want_code, "%s exit code" % name)
        got = normalize(name, text)
        path = os.path.join(EXPECTED, name)
        if UPDATE:
            with open(path, "w", encoding="utf-8") as f:
                f.write(got)
            return
        with open(path, encoding="utf-8") as f:
            self.assertEqual(got, f.read(), "%s differs from expected (HOW_UPDATE_EXPECTED=1 to accept)" % name)

    def fx(self, *parts):
        return os.path.join(FIX, *parts)

    def test_graphs_check(self):
        code, text = self.run_script("graph_to_mermaid.py", self.fx("graphs.json"), "--check")
        self.expect("graphs-check.json", code, text, 0)

    def test_answer_embed(self):
        code, text = self.run_script("graph_to_mermaid.py", self.fx("graphs.json"), "--embed", self.fx("explanation.md"))
        self.expect("answer.md", code, text, 0)

    def test_citations(self):
        code, text = self.run_script("check_citations.py", self.fx("explanation.md"), "--repo", self.fx("repo"))
        self.expect("citations.json", code, text, 0)

    def test_explorer_report_citations(self):
        code, text = self.run_script("check_citations.py", self.fx("explore-1-update.md"), "--repo", self.fx("repo"))
        self.expect("citations.explore-1.json", code, text, 0)

    def test_broken_citations_fail(self):
        code, text = self.run_script("check_citations.py", self.fx("explanation.broken.md"), "--repo", self.fx("repo"))
        self.expect("citations.broken.json", code, text, 1)
        kinds = sorted(p["kind"] for p in json.loads(text)["problems"])
        self.assertEqual(kinds, ["identifier_not_near", "not_found", "out_of_range"])

    def test_page(self):
        code, text = self.run_script("check_page.py", self.fx("page", "index.html"), "--graphs", self.fx("graphs.json"))
        self.expect("page-check.json", code, text, 0)


if __name__ == "__main__":
    unittest.main()
