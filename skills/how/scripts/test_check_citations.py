"""Tests for check_citations.py. Run: python3 -m unittest discover -s skills/how/scripts"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import check_citations  # noqa: E402

STORE_PY = "\n".join(
    ["# store module"]
    + ["# filler %d" % i for i in range(2, 40)]
    + ["def refresh_products(store):",          # line 40
       "    return store.load()",
       "",
       "def apply_quantity(store, qty):",       # line 43
       "    store.qty = qty"]
    + ["# filler %d" % i for i in range(45, 120)]
    + ["def far_away():",                       # line 120
       "    pass"]
) + "\n"

AUTH_PY = "\n".join(["import hmac", "", "def verify_hmac(body, sig):", "    return hmac.compare_digest(body, sig)"]) + "\n"


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = self.tmp.name
        self._write("src/app/store.py", STORE_PY)
        self._write("src/app/auth.py", AUTH_PY)
        self._write("pkg/a/util.py", "x = 1\n")
        self._write("pkg/b/util.py", "y = 2\n")
        # a linked worktree must not make paths ambiguous
        self._write(".claude/worktrees/w1/src/app/auth.py", AUTH_PY)
        self._write(".claude/worktrees/w1/.git", "gitdir: /x/.git/worktrees/w1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, rel, text):
        full = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def run_doc(self, text):
        doc = os.path.join(self.repo, "explanation.md")
        with open(doc, "w", encoding="utf-8") as f:
            f.write(text)
        return check_citations.check(doc, self.repo)

    def kinds(self, report, severity=None):
        return [p["kind"] for p in report["problems"] if severity is None or p["severity"] == severity]

    def test_existing_file_and_line(self):
        r = self.run_doc("Products refresh in `src/app/store.py:40`.\n")
        self.assertTrue(r["ok"])
        self.assertEqual(r["counts"]["citations"], 1)
        self.assertEqual(r["citations"][0]["status"], "ok")

    def test_missing_file(self):
        r = self.run_doc("See `src/app/nope.py:3`.\n")
        self.assertFalse(r["ok"])
        self.assertEqual(self.kinds(r), ["not_found"])

    def test_line_out_of_range(self):
        r = self.run_doc("See `src/app/auth.py:99`.\n")
        self.assertFalse(r["ok"])
        self.assertEqual(self.kinds(r), ["out_of_range"])
        self.assertIn("4 lines", r["problems"][0]["message"])

    def test_range_and_list(self):
        r = self.run_doc("Ranges `src/app/store.py:40-44` and `src/app/store.py:40,120` and `src/app/store.py:L43-L44`.\n")
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual([c["ranges"] for c in r["citations"]], [[[40, 44]], [[40, 40], [120, 120]], [[43, 44]]])

    def test_range_end_out_of_range(self):
        r = self.run_doc("See `src/app/auth.py:2-10`.\n")
        self.assertEqual(self.kinds(r), ["out_of_range"])

    def test_reversed_range(self):
        r = self.run_doc("See `src/app/auth.py:3-1`.\n")
        self.assertEqual(self.kinds(r), ["bad_range"])

    def test_bound_identifier_hit(self):
        r = self.run_doc("`store.refresh_products` (`src/app/store.py:41`) reloads the catalog.\n")
        self.assertTrue(r["ok"], r["problems"])
        ids = r["citations"][0]["identifiers"]
        self.assertEqual([(i["name"], i["bound"], i["found"]) for i in ids], [("store.refresh_products", True, True)])

    def test_bound_identifier_miss_is_error(self):
        # far_away is at line 120, cited line is 40: outside +/-15
        r = self.run_doc("**`far_away`**（`src/app/store.py:40`）does nothing.\n")
        self.assertFalse(r["ok"])
        self.assertEqual(self.kinds(r, "error"), ["identifier_not_near"])
        self.assertIn("line 120", r["problems"][0]["message"])

    def test_identifier_inside_citation_span(self):
        r = self.run_doc("Entry: `src/app/auth.py:3 verify_hmac`.\n")
        self.assertTrue(r["ok"], r["problems"])
        r = self.run_doc("Entry: `src/app/auth.py:3 apply_quantity`.\n")
        self.assertEqual(self.kinds(r, "error"), ["identifier_not_near"])

    def test_sentence_identifier_miss_is_warning(self):
        r = self.run_doc("The handler at `src/app/auth.py:3` later calls `store.apply_quantity` somewhere.\n")
        self.assertTrue(r["ok"])  # warnings do not fail
        self.assertEqual(self.kinds(r, "warning"), ["identifier_not_near"])

    def test_sentence_identifier_hit_any_citation(self):
        r = self.run_doc("Both `src/app/auth.py:3` and `src/app/store.py:43` matter; `apply_quantity` sets qty.\n"
                         "Then `verify_hmac` runs. Unrelated: `src/app/store.py:120`.\n")
        # `apply_quantity` is in the first sentence near store.py:43 -> fine.
        # `verify_hmac` is in a sentence without citations -> not checked.
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(self.kinds(r), [])

    def test_identifier_found_anywhere_reports_line(self):
        r = self.run_doc("`refresh_products` (`src/app/store.py:120`).\n")
        self.assertIn("found at line 40 instead", r["problems"][0]["message"])

    def test_identifier_absent_from_file(self):
        r = self.run_doc("`no_such_function` (`src/app/store.py:40`).\n")
        self.assertIn("not in this file", r["problems"][0]["message"])

    def test_abbreviated_path_is_warning_and_still_checked(self):
        r = self.run_doc("`verify_hmac` (`auth.py:3`) and `app/store.py:40` and `src/.../store.py:43`.\n")
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(self.kinds(r), ["abbreviated", "abbreviated", "abbreviated"])
        self.assertEqual(r["citations"][0]["resolved"], "src/app/auth.py")
        self.assertIn("shorthand for src/app/auth.py", r["problems"][0]["message"])
        r = self.run_doc("`auth.py:50`.\n")
        self.assertEqual(self.kinds(r), ["abbreviated", "out_of_range"])

    def test_ambiguous_shorthand(self):
        r = self.run_doc("See `util.py:1`.\n")
        self.assertEqual(self.kinds(r), ["ambiguous"])
        self.assertIn("pkg/a/util.py", r["problems"][0]["message"])

    def test_skips_fenced_code_and_urls(self):
        r = self.run_doc("```\nsrc/app/nope.py:1\n```\nVisit http://example.com:8080 or https://x.io/a.py:3.\n")
        self.assertEqual(r["counts"]["citations"], 0)

    def test_plain_text_citation_with_trailing_period(self):
        r = self.run_doc("It lives in src/app/store.py:40.\nAlso 见 src/app/auth.py:3。\n")
        self.assertEqual(r["counts"]["citations"], 2)
        self.assertTrue(r["ok"], r["problems"])

    def test_filename_tokens_are_not_identifiers(self):
        r = self.run_doc("`store.py` is cited at `src/app/auth.py:3` with `nil`.\n")
        self.assertEqual(self.kinds(r), [])

    def test_cli_json_and_exit_code(self):
        doc = os.path.join(self.repo, "e.md")
        with open(doc, "w", encoding="utf-8") as f:
            f.write("Bad `src/app/auth.py:99`.\n")
        script = os.path.join(HERE, "check_citations.py")
        p = subprocess.run([sys.executable, script, doc, "--repo", self.repo],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(p.returncode, 1)
        report = json.loads(p.stdout)
        self.assertFalse(report["ok"])
        self.assertIn("out_of_range", p.stderr)
        with open(doc, "w", encoding="utf-8") as f:
            f.write("Good `src/app/auth.py:3`.\n")
        p = subprocess.run([sys.executable, script, doc, "--repo", self.repo],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(p.returncode, 0)
        out = os.path.join(self.repo, "run", "citations.json")
        p = subprocess.run([sys.executable, script, doc, "--repo", self.repo, "--out", out],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        with open(out, encoding="utf-8") as f:
            self.assertTrue(json.load(f)["ok"])


if __name__ == "__main__":
    unittest.main()
