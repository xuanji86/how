"""Tests for run_dir_guard.py. Run: python3 -m unittest discover -s hooks"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from typing import Optional

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "run_dir_guard.py")
PLUGIN = os.path.dirname(HERE)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self.tmp.name)
        self.runs = os.path.join(self.home, ".cache", "how", "runs")
        self.run_dir = os.path.join(self.runs, "repo-20261206-120000")
        os.makedirs(self.run_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, tool, tool_input, agent: Optional[str] = "how:how-explorer", cwd="/somewhere/repo"):
        data = {"session_id": "s", "cwd": cwd, "hook_event_name": "PreToolUse",
                "tool_name": tool, "tool_input": tool_input}
        if agent is not None:
            data["agent_type"] = agent
            data["agent_id"] = "a1"
        env = dict(os.environ, HOME=self.home, CLAUDE_PLUGIN_ROOT=PLUGIN)
        p = subprocess.run([sys.executable, GUARD], input=json.dumps(data), env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        if not p.stdout.strip():
            return None, ""
        out = json.loads(p.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        return out["permissionDecision"], out["permissionDecisionReason"]

    # --- callers the guard must leave alone ---
    def test_main_session_untouched(self):
        self.assertEqual(self.call("Write", {"file_path": "/etc/x"}, agent=None), (None, ""))
        self.assertEqual(self.call("Bash", {"command": "rm -rf /tmp/x"}, agent=None), (None, ""))

    def test_other_agents_untouched(self):
        for agent in ("Explore", "general-purpose", "other-plugin:writer", "how-like-but-not-plugin"):
            self.assertEqual(self.call("Write", {"file_path": "/etc/x"}, agent=agent), (None, ""))

    # --- how:* writes ---
    def test_write_inside_run_dir_allowed(self):
        for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")):
            d, _ = self.call(tool, {key: os.path.join(self.run_dir, "explore-1.md")})
            self.assertEqual(d, "allow", tool)
        d, _ = self.call("Write", {"file_path": os.path.join(self.run_dir, "page", "index.html")}, agent="how:how-page")
        self.assertEqual(d, "allow")

    def test_write_outside_denied_with_reason(self):
        d, reason = self.call("Write", {"file_path": "/somewhere/repo/src/a.py"})
        self.assertEqual(d, "deny")
        self.assertIn("may only write inside a run directory", reason)
        self.assertIn("/somewhere/repo/src/a.py", reason)

    def test_relative_path_resolved_against_cwd(self):
        d, _ = self.call("Write", {"file_path": "notes.md"}, cwd=self.run_dir)
        self.assertEqual(d, "allow")
        d, _ = self.call("Write", {"file_path": "notes.md"}, cwd="/somewhere/repo")
        self.assertEqual(d, "deny")

    def test_traversal_and_runs_root_itself_denied(self):
        d, _ = self.call("Write", {"file_path": os.path.join(self.run_dir, "..", "..", "evil.md")})
        self.assertEqual(d, "deny")
        d, _ = self.call("Write", {"file_path": os.path.join(self.runs, "loose.md")})
        self.assertEqual(d, "deny")
        d, _ = self.call("Write", {"file_path": self.runs + "-sibling/x.md"})
        self.assertEqual(d, "deny")
        d, _ = self.call("Write", {})
        self.assertEqual(d, "deny")

    def test_symlink_escape_denied(self):
        outside = os.path.join(self.home, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.run_dir, "link"))
        d, _ = self.call("Write", {"file_path": os.path.join(self.run_dir, "link", "x.md")})
        self.assertEqual(d, "deny")

    # --- reads ---
    def test_reads(self):
        self.assertEqual(self.call("Read", {"file_path": os.path.join(self.run_dir, "a.md")})[0], "allow")
        self.assertEqual(self.call("Read", {"file_path": os.path.join(PLUGIN, "skills", "how", "SKILL.md")})[0], "allow")
        self.assertEqual(self.call("Grep", {"pattern": "x", "path": self.run_dir})[0], "allow")
        # repo reads go through the normal permission flow
        self.assertEqual(self.call("Read", {"file_path": "/somewhere/repo/a.py"}), (None, ""))
        self.assertEqual(self.call("Glob", {"pattern": "**/*.py"}), (None, ""))

    # --- how-page Bash ---
    def test_bash_checker_allowed(self):
        script = os.path.join(PLUGIN, "skills", "how", "scripts", "check_page.py")
        cmd = 'python3 %s "%s/page/index.html" --graphs %s/graphs.json' % (script, self.run_dir, self.run_dir)
        self.assertEqual(self.call("Bash", {"command": cmd}, agent="how:how-page")[0], "allow")

    def test_bash_out_flag_confined(self):
        script = os.path.join(PLUGIN, "skills", "how", "scripts", "check_page.py")
        ok = "python3 %s p.html --graphs g.json --out %s/page/check.json" % (script, self.run_dir)
        self.assertEqual(self.call("Bash", {"command": ok}, agent="how:how-page")[0], "allow")
        for bad in ("--out /somewhere/repo/x.json", "--out=/etc/x", "--out", "--out %s/x.json" % self.runs,
                    "--ou /etc/x", "--o=/etc/x"):
            cmd = "python3 %s p.html --graphs g.json %s" % (script, bad)
            d, reason = self.call("Bash", {"command": cmd}, agent="how:how-page")
            self.assertEqual(d, "deny", bad)
            self.assertIn("--out", reason)

    def test_bash_interpreter_in_run_dir_denied(self):
        script = os.path.join(PLUGIN, "skills", "how", "scripts", "check_page.py")
        cmd = "%s/python3 %s x --graphs g.json" % (self.run_dir, script)
        self.assertEqual(self.call("Bash", {"command": cmd}, agent="how:how-page")[0], "deny")

    def test_checkers_reject_abbreviated_flags(self):
        script = os.path.join(PLUGIN, "skills", "how", "scripts", "check_page.py")
        p = subprocess.run([sys.executable, script, "x.html", "--graphs", "g.json", "--ou", "/tmp/x"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("unrecognized arguments", p.stderr)

    def test_bash_other_commands_denied(self):
        script = os.path.join(PLUGIN, "skills", "how", "scripts", "check_page.py")
        for cmd in ("rm -rf /", "cd /tmp && python3 %s x" % script, "python3 %s x > /etc/out" % script,
                    "python3 %s x; touch /tmp/p" % script, "python3 -c 'open(1)'", "python3 /tmp/check_page.py x",
                    "python3 %s $(whoami)" % script, ""):
            d, reason = self.call("Bash", {"command": cmd}, agent="how:how-page")
            self.assertEqual(d, "deny", cmd)
            self.assertIn("checker scripts", reason)

    def test_other_tools_no_decision(self):
        self.assertEqual(self.call("WebFetch", {"url": "https://x"}), (None, ""))

    def test_malformed_input_never_blocks(self):
        p = subprocess.run([sys.executable, GUARD], input="not json",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((p.returncode, p.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
