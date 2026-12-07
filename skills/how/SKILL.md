---
name: how
description: Explain how something works in this codebase by exploring code and producing a clear architectural explanation. Optionally critique the architecture for issues.
---

# How

Explore the codebase to answer "how does X work?" questions. Produce clear architectural explanations at the level of a senior engineer onboarding onto a subsystem — enough to build a working mental model, not so much that it reads like annotated source code.

Two modes:

1. **Explain** (default) — explore the codebase and produce a clear explanation
2. **Critique** — explain first, then spawn multiple models to independently identify architectural issues

Either mode can also produce a **page** (a single HTML file with drawn diagrams), but only when the user asks for one.

## Hand-offs Are Files (hard rules)

Every run gets a run directory outside the repository, `~/.cache/how/runs/<repo-basename>-<YYYYmmdd-HHMMSS>/`. Each subagent writes its output there, and the next step reads the file.

1. **Pass paths, never content.** A prompt for the next subagent names the files it must read. It never contains a subagent's output.
2. **Never retell.** Do not paraphrase, summarize, compress, excerpt or "clean up" a subagent's output, for a prompt or for the user. Retelling loses facts.
3. **Verbatim fallback.** If a subagent could not write its file and returned its output in its reply instead, save that reply with the Write tool byte for byte — no edits, no trimming — to the path it should have written, then pass the path.
4. **Show files as they are.** What the user sees is `answer.md`, generated from the explainer's files by a script.

The explorer, explainer and page agents can write files, but the plugin's PreToolUse hook (`hooks/run_dir_guard.py`) lets them write only inside `~/.cache/how/runs/<run>/` and refuses everything else, so they still cannot modify the repository. The hook only acts on `how:*` subagents; it does nothing in the main session or for other agents.

`SKILL_DIR` below is this skill's base directory (shown when the skill loaded); the checker scripts are in `SKILL_DIR/scripts/` and the templates in `SKILL_DIR/references/`. Pass absolute paths to subagents.

## Explain Mode

### Step 1 — Understand the Question and Assess Complexity

Parse what the user is asking about. They might say:

- "How does message virtualization work?" — a subsystem
- "How do we handle billing for on-demand usage?" — a feature flow
- "How is the auth service structured?" — an architectural overview
- "Walk me through what happens when a user sends a message" — a runtime trace

Identify the scope. If it's ambiguous, make your best guess and state your interpretation before exploring. Don't ask — explore and let the user redirect if you're off.

**Page or not.** Make a page only when the question asks for one: a page, web page, HTML, an artifact, a picture or diagram to look at ("make it a page", "render it as an artifact", "draw it"; 页面、网页、做成页面、出图、画图、图示、可视化、artifact). Otherwise no page. Note whether the user said not to publish ("don't publish", "local only", 不要发布、只要本地).

**Create the run directory** before spawning anything:

```bash
python3 SKILL_DIR/scripts/new_run.py
```

It prints `ROOT=` (the repository's git top level, or the current directory outside git) and `RUN=` (a new, unique `~/.cache/how/runs/<repo>-<YYYYmmdd-HHMMSS>`). Keep both absolute paths and spell them out in every later command and prompt; shell state does not persist between calls. Run the scripts exactly as shown — one plain `python3` command each, with `--out` instead of shell redirects, so a permission rule can allow them. Write `RUN/question.md` with the question as asked, your interpretation, the mode, and whether a page was requested.

**Assess complexity to decide the approach:**

- **Simple** (a single module, a small utility, a narrow question like "how does function X work"): Skip explorer agents entirely. The explainer agent explores and explains in a single pass. Go directly to Step 2b.
- **Complex** (a subsystem spanning multiple files/services, a cross-cutting feature, a full architectural overview): Spawn parallel explorer agents first, then hand off to the explainer. Go to Step 2a.

When in doubt, lean toward the simple path — you can always spawn explorers if the explainer hits a wall.

### Step 2a — Explore (complex questions only)

Decompose the question into 2-4 parallel exploration angles. Each angle should cover a distinct slice of the subsystem so the explorers aren't duplicating work. For example, if the question is "how does message virtualization work?", you might split into:

- Explorer 1: the data model and state management
- Explorer 2: the rendering pipeline and DOM interaction
- Explorer 3: the scroll/measurement infrastructure

The right decomposition depends on the question — use your judgment. For narrow questions, 2 explorers is fine. For broad subsystems, use up to 4.

Spawn all explorers in a single message:

- `subagent_type`: `how:how-explorer` (runs on Sonnet; Read, Grep, Glob, plus Write confined to the run directory)

Each explorer gets the same base prompt from `references/explorer-prompt.md`, plus a specific exploration angle telling it which slice to focus on and its own report path, `RUN/explore-<n>-<angle-slug>.md`. Each explorer should:
- Start broad: Glob for relevant directories, Grep for key types/interfaces/class names
- Follow the thread: once you find an entry point, trace the call chain — callers, callees, data flow, type definitions
- Read the actual code, don't guess from file names
- Stop when you can describe the full path from input to output (or from trigger to effect) without hand-waving any step
- Note things that are surprising, non-obvious, or that a newcomer would get wrong

Each explorer writes structured findings to its report file — the components it found, the flow it traced, the files it read, and anything non-obvious — and replies with just the path. Overlap between explorers is fine — the explainer will reconcile.

When all explorers are done, confirm every report file exists (Glob `RUN/explore-*.md`). Apply the verbatim fallback (hard rule 3) to any explorer that returned its report inline. Do not read the reports into your own context to relay them; the explainer reads them.

Then proceed to Step 3.

### Step 2b — Direct Explain (simple questions)

Spawn a single subagent that explores and explains in one pass:

- `subagent_type`: `how:how-explainer` (runs on Opus; Read, Grep, Glob, plus Write/Edit confined to the run directory)

This agent does its own exploration (Glob, Grep, Read) and writes the explanation directly. Build its prompt from `references/explainer-prompt.md` with `{EXPLORER_REPORT_PATHS}` set to "None — explore the code yourself first." — the agent follows the same structure, it just doesn't have explorer reports as input.

Proceed to Step 4.

### Step 3 — Synthesize (complex questions only)

Once all explorers have returned, spawn a single subagent to synthesize their findings into one coherent explanation:

- `subagent_type`: `how:how-explainer` (runs on Opus; Read, Grep, Glob, plus Write/Edit confined to the run directory)

The explainer gets the paths of all explorer reports and writes the human-facing explanation (see output format below). Read `references/explainer-prompt.md` for the full prompt template; fill `{QUESTION}`, `{REPO_ROOT}` = `ROOT`, `{EXPLORER_REPORT_PATHS}` = the report paths one per line, `{GRAPHS_SCHEMA_PATH}` = `SKILL_DIR/references/graphs-schema.md`, `{EXPLANATION_PATH}` = `RUN/explanation.md`, `{GRAPHS_PATH}` = `RUN/graphs.json`. The explainer reconciles overlapping findings, resolves contradictions, and weaves the separate slices into a unified picture.

### Step 4 — Check (always)

Run both checkers. They are deterministic; their verdict, not your impression, decides whether a citation or diagram is verified.

```bash
python3 SKILL_DIR/scripts/graph_to_mermaid.py RUN/graphs.json --check --out RUN/graphs-check.json
python3 SKILL_DIR/scripts/check_citations.py RUN/explanation.md --repo ROOT --out RUN/citations.json
```

Each writes a JSON report to `--out` and prints a summary to stderr; exit 0 means no errors. `check_citations.py` verifies that each `path:line` file exists (flagging shorthand paths it could resolve as `abbreviated` warnings), that the lines exist, and that identifiers written next to a citation appear within 15 lines of it. `graph_to_mermaid.py --check` verifies the graphs.json schema: unique ids, edge endpoints exist, every edge has a label.

If either exits non-zero, run **one** fix round: spawn a fresh `how:how-explainer` with the Fix Round template at the end of `references/explainer-prompt.md` (it gets the four paths, not the errors retyped), then rerun both commands with `--out RUN/graphs-check.round2.json` and `--out RUN/citations.round2.json`, keeping the first reports as they are. The latest round is the verdict. Errors still left after that round are not fixed further; they go into the **Unverified** list in Step 5. Never drop them silently.

### Step 5 — Present

If a page was requested, do Step 6 first, then present. Build the answer from the explainer's files, with each `<!-- graph: ID -->` placeholder replaced by the graph's Mermaid block:

```bash
python3 SKILL_DIR/scripts/graph_to_mermaid.py RUN/graphs.json --embed RUN/explanation.md --out RUN/answer.md
```

Show `answer.md` to the user exactly as written — do not edit, shorten or rephrase it; the explainer's communication is the product. Below it, add a short footer of your own:

- **Unverified** — every error left in the latest citation and graph reports, copied from the checkers' summary lines. If there are none, one line with the citation count, e.g. "All 42 citations checked (3 warnings)."
- The run directory path.
- If a page was requested, its result from Step 6.

### Step 6 — Page (only when the user asked for one)

1. **Build.** Spawn `how:how-page` (Sonnet; Read, Write, Glob, Grep, and Bash limited by the hook to the checker scripts). Build its prompt from `references/page-prompt.md` with `{EXPLANATION_PATH}`, `{GRAPHS_PATH}`, `{GRAPHS_SCHEMA_PATH}`, `{PAGE_PATH}` = `RUN/page/index.html` and `{CHECK_PAGE_SCRIPT}` = `SKILL_DIR/scripts/check_page.py`. It draws each graph as inline SVG from graphs.json and runs the checker itself.
2. **Check it yourself.** Do not take the agent's word for it:

   ```bash
   python3 SKILL_DIR/scripts/check_page.py RUN/page/index.html --graphs RUN/graphs.json --out RUN/page/check.json
   ```

   It checks the hosting rules (DOCTYPE, allowed external hosts only, no Mermaid, no sandbox-blocked calls, light/dark theme handling) and the diagrams (role="img" with an aria-label equal to the figcaption, unique marker ids, and nodes and edges matching graphs.json exactly, labels included). On errors, give one fresh `how:how-page` the page path and `RUN/page/check.json` to fix, and check again. A page that still has errors is reported with them and is not published.
3. **Look at it.** Serve the run's page folder locally as a background command (pick another port if 8765 is taken), and stop that background command when done:

   ```bash
   python3 -m http.server 8765 --bind 127.0.0.1 --directory RUN/page
   ```

   With a browser tool available in this session, view `http://127.0.0.1:8765/index.html` in three states: light (`document.documentElement.dataset.theme = "light"`), dark (`"dark"`), and a 360px-wide viewport, where `document.documentElement.scrollWidth <= innerWidth` must hold (no horizontal overflow). Save the screenshots as `RUN/page/shots/light.png`, `dark.png` and `w360.png` if the tool can write files; if it can only show them, write `RUN/page/shots/README.md` listing what you saw in each state and the overflow measurement. With no browser tool, write `RUN/page/shots/README.md` saying "Not screenshot-verified" and why, and say so in the footer. Never launch a headless browser by hand for this.
4. **Publish.** Only when a page was requested and the user did not say not to publish. If this session has the claude-artifacts MCP server (tools such as `publish_files` and `guide`), first read its `guide` as that server asks (the pages and diagrams topics), then publish `RUN/page/index.html` as `index.html` with `publish_files`, and give the user the link. Without that server, or when told not to publish, give the local path `RUN/page/index.html`.

### Output Format

The explanation should follow this structure, but adapt it to what makes sense for the question. Not every section is needed for every question.

**Overview** — 1-2 paragraphs. What is this thing, what does it do, why does it exist. Someone should be able to read this and decide whether they need to keep reading.

**Key Concepts** — The important types, services, or abstractions. Brief definition of each, not exhaustive — just the ones needed to understand the rest.

**How It Works** — The core of the explanation. Walk through the flow: what triggers it, what happens step by step, where does data go, what are the decision points. Use prose, not pseudocode. Reference specific files and functions so the reader can go look, but don't dump code blocks unless a specific snippet is genuinely necessary to understand the point.

**Where Things Live** — A brief map of the relevant files/directories. Not every file — just the ones someone would need to find to start working in this area.

**Gotchas** — Things that are non-obvious, surprising, or that would trip someone up. Historical context that explains why something looks weird. Known sharp edges.

## Critique Mode

Triggered when the user asks for architectural issues, problems, or improvements — not just understanding.

### Step 1 — Explain First

Run the full explain flow above (Steps 1-5). You need to understand the architecture before you can critique it.

### Step 2 — Spawn Critics

After the explanation is complete, spawn architectural critics. Launch all in a single message:

| Critic | How it runs | Model |
|--------|-------------|-------|
| Critic A | Agent tool, `subagent_type`: `how:how-critic` | `opus` |
| Critic B | Agent tool, `subagent_type`: `how:how-critic-mythos` | Mythos (pinned in the agent; no `model` parameter) |
| Critic C | Codex CLI via Bash, `run_in_background: true` | Codex default |

For A, pass the model in the Agent tool's `model` parameter. For B, pass no `model`: the Agent tool's `model` parameter has no Mythos alias, so `how:how-critic-mythos` pins the full model ID in its own definition (update that ID when a newer Mythos ships). Both critic agents only have Read, Grep, and Glob, so they are read-only by construction.

Read `references/critic-prompt.md` for the prompt template. Each critic gets:
1. The path of the explanation from Step 1, `RUN/explanation.md` (so they don't waste time re-exploring) — the path, not the text
2. The relevant file paths (so they can read the actual code)
3. The architectural critique rubric from `references/critique-rubric.md`

**Critic C (Codex).** Run it from the target repository root in a read-only sandbox, feeding the same filled-in critic prompt on stdin. Use `command codex` so a shell function or alias named `codex` cannot intercept the call:

```bash
out="RUN/critic-c.md"
command codex exec --sandbox read-only --skip-git-repo-check --ephemeral --color never \
  -C "<absolute repo root>" -o "$out" - > "$out.log" 2>&1 <<'HOW_CRITIC_EOF'
<filled-in critic prompt>
HOW_CRITIC_EOF
echo "codex exit=$?"; cat "$out"
```

If Critic B fails because Mythos is unavailable on this account, rerun it as `how:how-critic` with `model: fable`, and if that fails too, with `model: sonnet`. Label it in the verdict with the model that actually ran, e.g. "Critic B (fallback: Claude Fable, Mythos unavailable)".

Fallback: if `command -v codex` finds nothing, the command exits non-zero, or the output file is empty, run Critic C as `how:how-critic` with `model: sonnet` instead, and label it in the verdict as "Critic C (fallback: Claude Sonnet, Codex unavailable)" with the reason. Never silently drop a critic.

### Step 3 — Lead Judgment

You're a pragmatic lead, not an aggregator.

Wait for all three critics (including the background Codex run) before judging. Categorize findings:
- **Act on** — Architectural problems worth fixing now
- **Consider** — Real concerns, but the cost/benefit is unclear
- **Noted** — Valid observations, low priority
- **Dismissed** — Wrong, missing context, or style preference

Present the explanation first (from Step 1, `answer.md` as is), then the critique verdict below it. The explanation should stand on its own — someone who just wants to understand the system shouldn't have to wade through critique.
