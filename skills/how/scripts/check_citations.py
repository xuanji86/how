#!/usr/bin/env python3
"""Check `path:line` citations in a /how explanation against the target repo.

Usage:
    python3 check_citations.py EXPLANATION.md --repo REPO_ROOT [--window 15]

Prints a JSON report on stdout and a human summary on stderr.
Exit code: 0 = no errors (warnings allowed), 1 = citation errors, 2 = bad usage.

What counts as a citation: `path/to/file.ext:12`, `file.ext:12-30`,
`file.ext:12,40`, `file.ext:L12-L30`, an absolute path, or a path with a
`...` segment standing for "some directories". Fenced code blocks are skipped.

Path resolution, in order:
  ok           the path exists relative to the repo root (or is absolute)
  abbreviated  not at that path, but exactly one repo file ends with it
               (e.g. `ExportCommands.swift:9` for `App/Menus/ExportCommands.swift`);
               a warning, and the lines are still checked against that file
  ambiguous    several repo files end with it (error)
  not_found    no repo file ends with it (error)

Identifier check: a backticked identifier such as `store.refresh_products` or
`verify_hmac` is looked up (its last segment, as a whole word) within
+/-WINDOW lines of the cited lines.
  - bound identifier (in the same backtick span as the citation, or the span
    right before it, as in "`Foo.bar` (`foo.py:12`)"): must be near that
    citation, else error `identifier_not_near`.
  - other backticked identifiers in the same sentence: must be near at least
    one citation of the sentence, else warning `identifier_not_near`.
"""

import argparse
import json
import os
import re
import sys

# lazy: fixed skip list of vendored/build dirs; add a --skip flag if a repo needs more.
SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".build", "build", "DerivedData", "dist",
    ".venv", "venv", "__pycache__", "Pods", "target", ".next", ".cache", ".tox",
}

# Code-span tokens that look like identifiers but mean nothing near a line.
NOISE_WORDS = {
    "nil", "null", "none", "true", "false", "self", "this", "undefined", "void",
    "let", "var", "const", "def", "func", "fn", "return", "async", "await",
}

# A token like `DocumentExport.swift` is a file name, not an identifier.
# lazy: extension list, not exhaustive; unknown extensions just get identifier-checked.
SOURCE_EXTS = {
    "py", "js", "jsx", "ts", "tsx", "mjs", "cjs", "swift", "m", "mm", "h", "hpp", "c",
    "cc", "cpp", "rs", "go", "rb", "php", "java", "kt", "kts", "scala", "cs", "fs",
    "md", "json", "yml", "yaml", "toml", "ini", "cfg", "html", "htm", "css", "scss",
    "sql", "sh", "bash", "zsh", "lua", "ex", "exs", "erl", "dart", "vue", "svelte",
    "xml", "plist", "gradle", "txt", "lock", "proto", "graphql",
}

PATH_SEG = r"[\w@+.\-…]+"
CITATION_RE = re.compile(
    r"(?<![\w/.\-:])"
    r"(?P<path>/?(?:" + PATH_SEG + r"/)*[\w@+\-][\w@+.\-]*\.[A-Za-z][A-Za-z0-9]*)"
    r"(?::|#)L?(?P<lines>\d+(?:\s*[-–]\s*L?\d+)?(?:\s*,\s*L?\d+(?:\s*[-–]\s*L?\d+)?)*)"
    r"(?!\w|\.\d)"
)
IDENT_RE = re.compile(r"^\.?[A-Za-z_$][\w$]*(?:(?:\.|::|#|->)[A-Za-z_$][\w$]*)*(?:\(\))?$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
BOUND_GAP_RE = re.compile(r"^[\s(（\[,:：—–*_-]*(?:(?:at|in|@|位于|在|见)\s*[(（]?\s*)?$")


def _is_linked_worktree(path):
    """A nested `git worktree` checkout (e.g. .claude/worktrees/x) duplicates the repo's files."""
    git = os.path.join(path, ".git")
    if not os.path.isfile(git):
        return False  # plain dir, or a nested repo with its own .git dir
    try:
        with open(git, encoding="utf-8", errors="replace") as f:
            return "/worktrees/" in f.read(4096)
    except OSError:
        return False


def build_index(repo):
    """Map basename -> list of repo-relative paths (posix separators)."""
    index = {}
    for dirpath, dirnames, filenames in os.walk(repo):
        dirnames[:] = [d for d in dirnames
                       if d not in SKIP_DIRS and not _is_linked_worktree(os.path.join(dirpath, d))]
        rel_dir = os.path.relpath(dirpath, repo)
        for name in filenames:
            rel = name if rel_dir == "." else os.path.join(rel_dir, name)
            index.setdefault(name, []).append(rel.replace(os.sep, "/"))
    return index


def _suffix_match(rel, parts):
    """True if rel's trailing components match parts; '...' in parts matches any run."""
    rel_parts = rel.split("/")

    def match(i, j):
        # i indexes parts from the end, j indexes rel_parts from the end
        if i < 0:
            return True
        if parts[i] in ("...", "…"):
            if i == 0:
                return True
            return any(match(i - 1, k) for k in range(j, -1, -1))
        if j < 0 or parts[i] != rel_parts[j]:
            return False
        return match(i - 1, j - 1)

    return match(len(parts) - 1, len(rel_parts) - 1)


def resolve(path, repo, index):
    """Return (status, resolved_relpath_or_abs, candidates)."""
    if os.path.isabs(path):
        if os.path.isfile(path):
            real_repo = os.path.realpath(repo)
            real = os.path.realpath(path)
            if real.startswith(real_repo + os.sep):
                return "ok", os.path.relpath(real, real_repo).replace(os.sep, "/"), []
            return "ok", path, []
        path = path.lstrip("/")
    has_ellipsis = any(p in ("...", "…") for p in path.split("/"))
    if not has_ellipsis and os.path.isfile(os.path.join(repo, path)):
        return "ok", path, []
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts:
        return "not_found", None, []
    candidates = sorted(r for r in index.get(parts[-1], []) if _suffix_match(r, parts))
    if len(candidates) == 1:
        return "abbreviated", candidates[0], candidates
    if len(candidates) > 1:
        return "ambiguous", None, candidates[:10]
    return "not_found", None, []


def parse_ranges(text):
    ranges = []
    for chunk in text.split(","):
        nums = [int(n) for n in re.findall(r"\d+", chunk)]
        ranges.append((nums[0], nums[-1]))
    return ranges


def split_sentences(line):
    """Split one markdown line into sentences without cutting backtick spans.

    Returns a list of (text, spans) where spans are (start, end) offsets of the
    inner text of each backtick span within that sentence's text.
    """
    sentences = []
    buf = []
    spans = []
    in_code = False
    code_start = 0
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "`":
            if in_code:
                spans.append((code_start, len(buf)))
            else:
                code_start = len(buf) + 1
            in_code = not in_code
            buf.append(ch)
            i += 1
            continue
        buf.append(ch)
        end_here = False
        if not in_code:
            if ch in "。！？!?；;":
                end_here = True
            elif ch == "." and (i + 1 == len(line) or line[i + 1].isspace()):
                end_here = True
        if end_here:
            sentences.append(("".join(buf), spans))
            buf, spans = [], []
        i += 1
    if buf:
        sentences.append(("".join(buf), spans))
    return sentences


def identifier_of(token):
    token = token.strip()
    if not IDENT_RE.match(token):
        return None
    core = token.lstrip(".")
    if core.endswith("()"):
        core = core[:-2]
    if core.lower() in NOISE_WORDS or len(core) < 3:
        return None
    last = re.split(r"\.|::|#|->", core)[-1]
    if "." in core and last.lower() in SOURCE_EXTS:
        return None  # a file name such as `DocumentExport.swift`
    return core


def last_segment(ident):
    return re.split(r"\.|::|#|->", ident)[-1]


class FileCache:
    def __init__(self, repo):
        self.repo = repo
        self.lines = {}

    def get(self, resolved):
        if resolved not in self.lines:
            full = resolved if os.path.isabs(resolved) else os.path.join(self.repo, resolved)
            with open(full, "rb") as f:
                self.lines[resolved] = f.read().decode("utf-8", errors="replace").splitlines()
        return self.lines[resolved]


def find_near(lines, ident, ranges, window):
    """Return (found_near, nearest_line_anywhere_or_None, match_kind)."""
    seg = last_segment(ident)
    word = re.compile(r"(?<![\w$])" + re.escape(seg) + r"(?![\w$])")
    hits = [i + 1 for i, text in enumerate(lines) if word.search(text)]
    if not hits:
        return False, None, None
    for a, b in ranges:
        lo, hi = a - window, b + window
        for h in hits:
            if lo <= h <= hi:
                kind = "full" if ident in lines[h - 1] else "last_segment"
                return True, h, kind
    centre = ranges[0][0]
    nearest = min(hits, key=lambda h: abs(h - centre))
    return False, nearest, None


def check(doc_path, repo, window=15):
    repo = os.path.abspath(repo)
    with open(doc_path, encoding="utf-8") as f:
        doc_lines = f.read().splitlines()
    index = build_index(repo)
    cache = FileCache(repo)
    citations = []
    problems = []

    def problem(severity, kind, doc_line, cite, message):
        problems.append({
            "severity": severity, "kind": kind, "doc_line": doc_line,
            "citation": cite, "message": message,
        })

    in_fence = False
    for doc_line_no, line in enumerate(doc_lines, 1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for sentence, spans in split_sentences(line):
            sent_cites = []
            for m in CITATION_RE.finditer(sentence):
                path = m.group("path")
                if "://" in sentence[max(0, m.start() - 3):m.start()]:
                    continue
                entry = {
                    "text": m.group(0), "doc_line": doc_line_no, "path": path,
                    "start": m.start(), "end": m.end(),
                    "ranges": parse_ranges(m.group("lines")),
                    "status": None, "resolved": None, "identifiers": [],
                }
                status, resolved, candidates = resolve(path, repo, index)
                entry["status"], entry["resolved"] = status, resolved
                if status == "abbreviated":
                    problem("warning", "abbreviated", doc_line_no, entry["text"],
                            "path not found from repo root; probably shorthand for %s" % resolved)
                elif status == "ambiguous":
                    problem("error", "ambiguous", doc_line_no, entry["text"],
                            "shorthand path matches several files: %s" % ", ".join(candidates))
                elif status == "not_found":
                    problem("error", "not_found", doc_line_no, entry["text"],
                            "no file at this path or ending with it in the repo")
                if resolved:
                    n = len(cache.get(resolved))
                    for a, b in entry["ranges"]:
                        if a > b:
                            entry["status"] = "bad_range"
                            problem("error", "bad_range", doc_line_no, entry["text"],
                                    "range start %d is after end %d" % (a, b))
                        elif a < 1 or b > n:
                            entry["status"] = "out_of_range"
                            problem("error", "out_of_range", doc_line_no, entry["text"],
                                    "line %d is outside %s (%d lines)" % (b if b > n else a, resolved, n))
                sent_cites.append(entry)
                citations.append(entry)
            if not sent_cites:
                continue

            # Identifiers: bound (same span / span right before a citation) vs sentence-level.
            bound = {}  # id(entry) -> [ident]
            loose = []
            for s, e in spans:
                token = sentence[s:e]
                inside = [c for c in sent_cites if c["start"] >= s and c["end"] <= e]
                if inside:
                    rest = token
                    for c in inside:
                        rest = rest.replace(c["text"], " ")
                    for word in re.split(r"[\s(),（），]+", rest):
                        ident = identifier_of(word)
                        if ident:
                            for c in inside:
                                bound.setdefault(id(c), []).append(ident)
                    continue
                ident = identifier_of(token)
                if not ident:
                    continue
                after = [c for c in sent_cites if c["start"] >= e]
                if after:
                    nxt = min(after, key=lambda c: c["start"])
                    gap = sentence[e + 1:nxt["start"]].rstrip("`")
                    if BOUND_GAP_RE.match(gap):
                        bound.setdefault(id(nxt), []).append(ident)
                        continue
                loose.append(ident)

            checkable = [c for c in sent_cites if c["resolved"] and c["status"] in ("ok", "abbreviated")]
            for c in sent_cites:
                for ident in bound.get(id(c), []):
                    rec = {"name": ident, "bound": True, "found": None, "line": None}
                    c["identifiers"].append(rec)
                    if c not in checkable:
                        continue
                    found, line_no, kind = find_near(cache.get(c["resolved"]), ident, c["ranges"], window)
                    rec.update(found=found, line=line_no, match=kind)
                    if not found:
                        where = ("found at line %d instead" % line_no) if line_no else "not in this file"
                        problem("error", "identifier_not_near", doc_line_no, c["text"],
                                "`%s` is not within +/-%d lines of the cited lines (%s)" % (ident, window, where))
            for ident in loose:
                if not checkable:
                    continue
                hit = None
                for c in checkable:
                    found, line_no, kind = find_near(cache.get(c["resolved"]), ident, c["ranges"], window)
                    if found:
                        hit = (c, line_no, kind)
                        break
                if hit:
                    hit[0]["identifiers"].append({"name": ident, "bound": False, "found": True,
                                                  "line": hit[1], "match": hit[2]})
                else:
                    for c in checkable:
                        c["identifiers"].append({"name": ident, "bound": False, "found": False, "line": None})
                    problem("warning", "identifier_not_near", doc_line_no,
                            ", ".join(c["text"] for c in checkable),
                            "`%s` is in the same sentence but not within +/-%d lines of any of its citations"
                            % (ident, window))

    for c in citations:
        c.pop("start", None)
        c.pop("end", None)
        c["ranges"] = [list(r) for r in c["ranges"]]
    errors = sum(1 for p in problems if p["severity"] == "error")
    warnings = len(problems) - errors
    return {
        "document": os.path.abspath(doc_path),
        "repo": repo,
        "window": window,
        "ok": errors == 0,
        "counts": {"citations": len(citations), "errors": errors, "warnings": warnings},
        "problems": problems,
        "citations": citations,
    }


def summary(report):
    c = report["counts"]
    out = ["citations: %d checked, %d error(s), %d warning(s)" % (c["citations"], c["errors"], c["warnings"])]
    for p in report["problems"]:
        out.append("- %s %s (doc line %d) %s: %s" % (
            p["severity"].upper(), p["kind"], p["doc_line"], p["citation"], p["message"]))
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
    ap.add_argument("document")
    ap.add_argument("--repo", required=True)
    ap.add_argument("--window", type=int, default=15)
    ap.add_argument("--out", help="write the report to this file instead of stdout")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.repo):
        print("repo root not found: %s" % args.repo, file=sys.stderr)
        return 2
    if not os.path.isfile(args.document):
        print("document not found: %s" % args.document, file=sys.stderr)
        return 2
    report = check(args.document, args.repo, args.window)
    emit(json.dumps(report, ensure_ascii=False, indent=2) + "\n", args.out)
    print(summary(report), file=sys.stderr)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
