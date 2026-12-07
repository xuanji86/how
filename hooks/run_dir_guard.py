#!/usr/bin/env python3
"""PreToolUse guard for the how plugin's own subagents.

Claude Code runs plugin hooks for every tool call, in the main session and in
every subagent. The hook input carries `agent_type` only inside a subagent
(for plugin agents it is "how:<name>"), so this guard acts only when
agent_type starts with "how:" and is a no-op everywhere else: the main
session and other plugins' agents never get a decision from it.

For how:* subagents:
  Write / Edit / MultiEdit / NotebookEdit
      allow inside ~/.cache/how/runs/<run>/..., deny anywhere else.
  Read / Glob / Grep
      allow inside the runs dir or this plugin (its reference files), so they
      read run artifacts without a prompt; elsewhere no decision (normal flow).
  Bash (only how-page has it)
      allow exactly `python3 <this plugin>/skills/how/scripts/<checker>.py args`
      with no shell operators; deny anything else.
Other tools: no decision.
"""

import json
import os
import re
import shlex
import sys

WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Glob", "Grep"}
SCRIPTS = {"check_page.py", "check_citations.py", "graph_to_mermaid.py"}
SHELL_META = re.compile(r"[;&|<>`$\n\r\\]|\(|\)")
PYTHON = re.compile(r"^(?:\S*/)?python3?(?:\.\d+)?$")


def runs_root():
    return os.path.realpath(os.path.join(os.path.expanduser("~"), ".cache", "how", "runs"))


def plugin_root():
    root = os.environ.get("CLAUDE_PLUGIN_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.realpath(root)


def resolve(path, cwd):
    if not path:
        return None
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path)
    return os.path.realpath(path)


def under(path, root, strict=False):
    """True if path is inside root (strict: and at least one level below it)."""
    if path is None:
        return False
    if path == root:
        return not strict
    return path.startswith(root + os.sep)


def decide(data):
    """Return (decision, reason) or None for no decision."""
    agent = data.get("agent_type") or ""
    if not agent.startswith("how:"):
        return None
    tool = data.get("tool_name") or ""
    ti = data.get("tool_input") or {}
    cwd = data.get("cwd")
    runs = runs_root()

    if tool in WRITE_TOOLS:
        raw = ti.get("file_path") or ti.get("notebook_path")
        path = resolve(raw, cwd)
        # must be inside a run dir: ~/.cache/how/runs/<run>/<file>
        if path and under(path, runs, strict=True) and os.path.dirname(path) != runs:
            return "allow", "how run directory"
        return "deny", ("%s subagents may only write inside a run directory under %s/<run>/. "
                        "Refused: %s. Write to the exact output path the lead gave you; "
                        "never write into the repository being explained." % (agent, runs, raw))

    if tool in READ_TOOLS:
        path = resolve(ti.get("file_path") or ti.get("path"), cwd)
        if under(path, runs) or under(path, plugin_root()):
            return "allow", "how run directory or plugin files"
        return None

    if tool == "Bash":
        cmd = (ti.get("command") or "").strip()
        why = bash_violation(cmd)
        if why is None:
            return "allow", "how checker script"
        return "deny", ("%s may run only the plugin's checker scripts, exactly as "
                        "`python3 %s/skills/how/scripts/<%s> ARGS` with no cd, pipes, redirects "
                        "or other shell operators. Refused (%s): %s"
                        % (agent, plugin_root(), "|".join(sorted(SCRIPTS)), why, cmd))
    return None


def bash_violation(cmd):
    if not cmd:
        return "empty command"
    if SHELL_META.search(cmd):
        return "shell operator"
    try:
        argv = shlex.split(cmd)
    except ValueError:
        return "unparsable quoting"
    if len(argv) < 2 or not PYTHON.match(argv[0]):
        return "not a python3 invocation"
    if "/" in argv[0] and under(os.path.realpath(argv[0]), runs_root()):
        return "interpreter inside a run directory"
    script = os.path.realpath(argv[1])
    allowed = {os.path.join(plugin_root(), "skills", "how", "scripts", s) for s in SCRIPTS}
    if script not in allowed:
        return "script is not one of the plugin's checkers"
    # --out makes a checker write a file: only into a run directory
    for i, arg in enumerate(argv):
        target = None
        name = arg.split("=", 1)[0]
        if name.startswith("--") and name != "--out" and len(name) > 2 and "--out".startswith(name):
            return "abbreviated --out option"
        if arg == "--out":
            target = argv[i + 1] if i + 1 < len(argv) else ""
        elif arg.startswith("--out="):
            target = arg[len("--out="):]
        if target is not None:
            if not target:
                return "--out must point inside a run directory"
            path = os.path.realpath(os.path.expanduser(target))
            if not under(path, runs_root(), strict=True) or os.path.dirname(path) == runs_root():
                return "--out must point inside a run directory"
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0  # not our business; never block on malformed input
    result = decide(data)
    if result is None:
        return 0
    decision, reason = result
    json.dump({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}, sys.stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
