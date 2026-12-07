"""Tests for new_run.py. Run: python3 -m unittest discover -s skills/how/scripts"""

import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "new_run.py")


class NewRunTests(unittest.TestCase):
    def run_script(self, home, cwd, *args):
        env = dict(os.environ, HOME=home)
        p = subprocess.run([sys.executable, SCRIPT] + list(args), cwd=cwd, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return dict(line.split("=", 1) for line in p.stdout.splitlines())

    def test_git_root_and_unique_dirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            home, repo = os.path.join(tmp, "home"), os.path.join(tmp, "My Repo")
            os.makedirs(os.path.join(repo, "src", "deep"))
            os.makedirs(home)
            subprocess.run(["git", "init", "-q", repo], check=True)
            a = self.run_script(home, os.path.join(repo, "src", "deep"))
            b = self.run_script(home, repo)
            self.assertEqual(a["ROOT"], repo)
            runs = os.path.join(home, ".cache", "how", "runs")
            self.assertEqual(os.path.dirname(a["RUN"]), runs)
            self.assertRegex(os.path.basename(a["RUN"]), r"^My Repo-\d{8}-\d{6}(-\d+)?$")
            self.assertNotEqual(a["RUN"], b["RUN"])  # same second -> suffixed, never reused
            self.assertTrue(os.path.isdir(a["RUN"]) and os.path.isdir(b["RUN"]))
            self.assertEqual(os.listdir(repo), [".git", "src"])  # nothing written into the repo

    def test_outside_git_uses_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            plain = os.path.join(tmp, "plain")
            os.makedirs(plain)
            out = self.run_script(tmp, tmp, "--root", plain)
            self.assertEqual(out["ROOT"], plain)
            self.assertTrue(os.path.basename(out["RUN"]).startswith("plain-"))


if __name__ == "__main__":
    unittest.main()
