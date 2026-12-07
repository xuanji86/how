# How — a Claude Code plugin for explaining codebases

A Claude Code plugin that adds the `/how` skill: ask how a subsystem, feature, or flow works, and the agent produces a clear architectural explanation at the level of a senior engineer onboarding onto a new area.

Forked from [poteto/how](https://github.com/poteto/how), which targets Cursor. This fork rewires the skill for Claude Code (see [Differences from upstream](#differences-from-upstream)); for Cursor, use the upstream repo.

## What it does

Two modes, picked automatically from your question:

- **Explain** (default) — explore the codebase and produce a structured explanation with sections for Overview, Key Concepts, How It Works, Where Things Live, and Gotchas.
- **Critique** — explain first, then spawn multiple independent critics across different models to surface architectural problems.

For complex questions that span multiple files or services, the skill decomposes the question into 2–4 parallel exploration angles and spawns explorer subagents that gather findings in parallel. A synthesis agent then reconciles their findings into a single coherent explanation. Simple questions skip the fan-out and run end-to-end in a single agent.

Ask for a page ("…, make it a page", "出页面") and the explanation also becomes a single self-contained HTML page with hand-drawn SVG diagrams, published as a claude.ai artifact when the claude-artifacts connector is available.

## How a run works

Every run writes to its own directory outside your repository:

```text
~/.cache/how/runs/<repo>-<YYYYmmdd-HHMMSS>/
├── question.md            the question, the interpretation, page or not
├── explore-<n>-<slug>.md  each explorer's report, as the explorer wrote it
├── explanation.md         the explainer's Markdown, with <!-- graph: ID --> placeholders
├── graphs.json            the diagrams as data (the only copy of each diagram)
├── graphs-check.json      graph schema check
├── citations.json         citation check (plus *.round2.json if a fix round ran)
├── answer.md              explanation.md with the graphs rendered as Mermaid; what you see
└── page/                  only when a page was asked for
    ├── index.html
    ├── check.json
    └── shots/             light.png, dark.png, w360.png, or a README saying why not
```

- **Files, not retelling.** Each subagent writes its output to the run directory and the next one reads the file. The lead passes only paths, and shows `answer.md` as generated; it never paraphrases or compresses a subagent's output.
- **Citations are checked.** `check_citations.py` verifies every `path:line` in the explanation: the file exists (shorthand paths it can resolve are flagged), the lines exist, and an identifier written next to a citation appears within 15 lines of it. Errors go back to the explainer for one fix round; what is still wrong is listed under **Unverified** in the answer.
- **One source per diagram.** The explainer writes diagrams to `graphs.json` (nodes, groups, and edges that must each carry a label; schema in `skills/how/references/graphs-schema.md`). `graph_to_mermaid.py` renders them as Mermaid for chat, and the page agent draws the same nodes and edges as SVG; `check_page.py` fails the page if a node or edge is added, dropped, or loses its label.
- **Pages are checked, then looked at.** `check_page.py` enforces the artifact host's rules (DOCTYPE, allowed hosts, no Mermaid, no sandbox-blocked calls, light/dark handling) and diagram accessibility. The lead then serves the page locally and screenshots it in light, dark and 360px width if the session has a browser tool, or records that it did not.

## Example prompts

- "How does message virtualization work?"
- "Walk me through what happens when a user sends a message"
- "How is the auth service structured? Also critique the design."
- "How does the auth middleware check permissions?"

## Install

```text
/plugin marketplace add xuanji86/how
/plugin install how@how
```

On Claude Code 2.1.275 or later this is one step: `/plugin install how --marketplace xuanji86/how`. Restart Claude Code after installing or updating.

To try a local checkout without installing: `claude --plugin-dir /path/to/how`.

## Usage

Ask a "how does X work?" question and Claude picks the skill up, or call it explicitly:

```text
/how:how How is the Markdown preview rendered and refreshed?
/how:how How does document export work? Also critique the design.
/how:how How does the preview stay in sync with the editor? Make it a page.
```

## Agents and models

The plugin ships five subagents. None of them can modify your code: the critics only have Read, Grep, and Glob, and the three that write files are confined to the run directory by a hook.

| Agent | Model | Tools | Role |
|-------|-------|-------|------|
| `how:how-explorer` | Sonnet | Read, Grep, Glob, Write* | Parallel exploration slices for complex questions; writes `explore-*.md` |
| `how:how-explainer` | Opus | Read, Grep, Glob, Write*, Edit* | Single-pass explain for simple questions; synthesis for complex ones; writes `explanation.md` and `graphs.json` |
| `how:how-page` | Sonnet | Read, Grep, Glob, Write*, Bash* | Builds `page/index.html` from the explanation and graphs.json, only when a page is asked for |
| `how:how-critic` | Opus (overridable per call) | Read, Grep, Glob | Critic A; also the fallback critic |
| `how:how-critic-mythos` | `claude-mythos-5-2` (pinned) | Read, Grep, Glob | Critic B |

\* Confined by `hooks/run_dir_guard.py`, a PreToolUse hook. Claude Code tags tool calls made inside a subagent with `agent_type` (`how:how-explorer` and so on), so the hook acts only on this plugin's agents: their writes are allowed inside `~/.cache/how/runs/<run>/` (without a permission prompt) and refused anywhere else, and `how-page` may run only the plugin's checker scripts in Bash. The main session and other plugins' agents never get a decision from it. The hook needs `python3`; without it the hook errors, which Claude Code treats as no decision, so those writes fall back to the normal permission prompt.

The critique pass runs three critics in parallel:

- **Critic A** — `how:how-critic` on Opus.
- **Critic B** — `how:how-critic-mythos`. The Agent tool's `model` parameter has no Mythos alias, so the agent pins the full model ID in its frontmatter. If the account has no Mythos access, the call fails with `model_not_found` and the skill reruns B on Fable, then Sonnet.
- **Critic C** — the [Codex CLI](https://github.com/openai/codex) for a cross-vendor view, run as `command codex exec --sandbox read-only` from the repo root. If Codex is missing, exits non-zero, or returns nothing, C reruns as `how:how-critic` on Sonnet.

The verdict always names the model each critic actually ran on, including any fallback.

Notes:

- The first Codex run in an interactive session asks for Bash permission.
- When a newer Mythos ships, update `model:` in `agents/how-critic-mythos.md`. Until then, a retired ID just falls back to Fable.

## Scripts

All are Python 3 standard library only (3.9+). The checkers write their report to stdout or `--out FILE`, print a summary on stderr, and exit non-zero on errors.

| Script | Does |
|--------|------|
| `skills/how/scripts/check_citations.py EXPLANATION.md --repo ROOT [--out FILE]` | Checks `path:line` citations against the repo |
| `skills/how/scripts/graph_to_mermaid.py GRAPHS.json [--check \| --embed EXPLANATION.md] [--out FILE]` | Validates graphs.json; renders Mermaid; builds `answer.md` |
| `skills/how/scripts/check_page.py index.html --graphs GRAPHS.json [--out FILE]` | Checks a page against the host rules and graphs.json |
| `skills/how/scripts/new_run.py` | Creates the run directory and prints `ROOT=` / `RUN=` |
| `hooks/run_dir_guard.py` | The PreToolUse hook above |

## Testing

**Day-to-day changes: run only the self-test.**

```bash
scripts/selftest.sh
```

It runs every checker against `tests/fixtures/run-sample/` (a trimmed real run — one explorer report, `explanation.md`, `graphs.json`, `page/index.html` — over a tiny synthetic repo, with the expected outputs in `expected/`), a deliberately broken explanation that must fail, the hook tests, and all unit tests. It takes a few seconds and calls no model. After an intended change to a checker's output, accept the new outputs with `HOW_UPDATE_EXPECTED=1 python3 -m unittest discover -s tests` and review the diff.

### Pre-release smoke test (real models)

Run once before tagging a release, not for routine changes. It takes the simple path — one explainer, one diagram, one page — on this repository, with narrow permissions and without publishing:

```bash
cd /path/to/how
claude -p "/how:how check_page.py 怎样确认页面里的 SVG 和 graphs.json 一致？只画一张图。出页面但不要发布。" \
  --plugin-dir "$PWD" \
  --settings '{"enabledPlugins":{"how@how":false}}' \
  --strict-mcp-config --permission-mode default \
  --allowedTools "Skill" "Agent" "Read" "Glob" "Grep" \
    "Write(~/.cache/how/**)" "Edit(~/.cache/how/**)" \
    "Bash(python3 $PWD/skills/how/scripts/*)" \
  --output-format stream-json --verbose < /dev/null > /tmp/how-smoke.jsonl
```

`--settings` keeps an installed copy of the plugin from loading next to the checkout; `--strict-mcp-config` leaves the run without browser tools, so it should record "Not screenshot-verified". Then check:

- The newest `~/.cache/how/runs/how-*/` holds `question.md`, `explanation.md`, `graphs.json` with one graph, `graphs-check.json` and `citations.json` with `"ok": true` (or the leftovers listed under Unverified), `answer.md`, `page/index.html`, `page/check.json` with `"ok": true`, and `page/shots/README.md`.
- The stream spawned one `how:how-explainer`, one `how:how-page` and no explorers, and the explainer's prompt names files rather than quoting them: `grep -o '"subagent_type":"[^"]*"' /tmp/how-smoke.jsonl | sort | uniq -c`.
- `git status` in the checkout is clean.

## Differences from upstream

- Added Claude Code packaging (`.claude-plugin/`), the five agents above, and the run-directory hook.
- `SKILL.md` names these agents instead of Cursor's `generalPurpose` / `readonly` parameters and Cursor model names.
- Hand-offs go through files in a run directory instead of the lead relaying subagent output, with deterministic checks for citations, diagrams and pages, and an optional page step. In `references/`, the explorer, explainer and critic templates change only where they take file paths and write files, the explainer's diagram paragraph points at `graphs.json`, and a fix-round template is appended; `graphs-schema.md` and `page-prompt.md` are new. The rubric matches upstream.
- Critics are Opus, Mythos, and Codex instead of Opus, Composer, and GPT.
- `.cursor-plugin/` is kept only to ease merging upstream changes. It is not maintained here.

## Structure

```text
how/
├── .claude-plugin/
│   ├── plugin.json
│   └── marketplace.json
├── .cursor-plugin/
│   └── plugin.json
├── agents/
│   ├── how-explorer.md
│   ├── how-explainer.md
│   ├── how-page.md
│   ├── how-critic.md
│   └── how-critic-mythos.md
├── scripts/
│   └── selftest.sh
├── tests/
│   ├── test_fixture.py
│   └── fixtures/run-sample/
├── hooks/
│   ├── hooks.json
│   ├── run_dir_guard.py
│   └── test_run_dir_guard.py
└── skills/
    └── how/
        ├── SKILL.md
        ├── references/
        │   ├── explainer-prompt.md
        │   ├── explorer-prompt.md
        │   ├── critic-prompt.md
        │   ├── critique-rubric.md
        │   ├── graphs-schema.md
        │   └── page-prompt.md
        └── scripts/
            ├── check_citations.py
            ├── graph_to_mermaid.py
            ├── check_page.py
            └── test_*.py
```

`SKILL.md` contains the top-level routing logic (simple vs. complex, explain vs. critique, page or not) and the run-directory rules. The `references/` folder holds the prompt templates that the agent hands to each subagent, the graphs.json schema, the page rules, and the critique rubric used during the critique pass.

## License

MIT
