#!/usr/bin/env python3
"""Create the run directory for one /how run and print its paths.

Usage:
    python3 new_run.py [--root DIR]

ROOT is the git top level of DIR (default: the current directory), or DIR
itself outside git. The run directory is
~/.cache/how/runs/<basename of ROOT>-<YYYYmmdd-HHMMSS>, with -2, -3, ...
appended if that name is taken. Prints two lines:

    ROOT=/abs/path/to/repo
    RUN=/Users/me/.cache/how/runs/repo-20261206-231500

One plain command, so it needs no shell substitutions (which permission
checks cannot see through) and never writes inside the repository.
"""

import argparse
import os
import subprocess
import sys
import time


def repo_root(start):
    try:
        out = subprocess.run(["git", "-C", start, "rev-parse", "--show-toplevel"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             universal_newlines=True, check=False)
        top = out.stdout.strip()
        if out.returncode == 0 and top:
            return os.path.realpath(top)
    except OSError:
        pass  # no git: fall back to the directory itself
    return os.path.realpath(start)


def create_run(root, now=None):
    runs = os.path.join(os.path.expanduser("~"), ".cache", "how", "runs")
    os.makedirs(runs, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    base = "%s-%s" % (os.path.basename(root.rstrip(os.sep)) or "root", stamp)
    n = 1
    while True:
        run = os.path.join(runs, base if n == 1 else "%s-%d" % (base, n))
        try:
            os.mkdir(run)
            return run
        except FileExistsError:
            n += 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--root", default=os.getcwd())
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        print("not a directory: %s" % args.root, file=sys.stderr)
        return 2
    root = repo_root(args.root)
    run = create_run(root)
    print("ROOT=%s" % root)
    print("RUN=%s" % run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
