# How — a Claude Code plugin for explaining codebases

A Claude Code plugin that adds the `/how` skill: ask how a subsystem, feature, or flow works, and the agent produces a clear architectural explanation at the level of a senior engineer onboarding onto a new area.

Forked from [poteto/how](https://github.com/poteto/how), which targets Cursor. This fork rewires the skill for Claude Code (see [Differences from upstream](#differences-from-upstream)); for Cursor, use the upstream repo.

## What it does

Two modes, picked automatically from your question:

- **Explain** (default) — explore the codebase and produce a structured explanation with sections for Overview, Key Concepts, How It Works, Where Things Live, and Gotchas.
- **Critique** — explain first, then spawn multiple independent critics across different models to surface architectural problems.

For complex questions that span multiple files or services, the skill decomposes the question into 2–4 parallel exploration angles and spawns explorer subagents that gather findings in parallel. A synthesis agent then reconciles their findings into a single coherent explanation. Simple questions skip the fan-out and run end-to-end in a single agent.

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
```

## Agents and models

The plugin ships four read-only subagents. Their tools are limited to Read, Grep, and Glob, so they cannot modify your code.

| Agent | Model | Role |
|-------|-------|------|
| `how:how-explorer` | Sonnet | Parallel exploration slices for complex questions |
| `how:how-explainer` | Opus | Single-pass explain for simple questions; synthesis for complex ones |
| `how:how-critic` | Opus (overridable per call) | Critic A; also the fallback critic |
| `how:how-critic-mythos` | `claude-mythos-5-2` (pinned) | Critic B |

The critique pass runs three critics in parallel:

- **Critic A** — `how:how-critic` on Opus.
- **Critic B** — `how:how-critic-mythos`. The Agent tool's `model` parameter has no Mythos alias, so the agent pins the full model ID in its frontmatter. If the account has no Mythos access, the call fails with `model_not_found` and the skill reruns B on Fable, then Sonnet.
- **Critic C** — the [Codex CLI](https://github.com/openai/codex) for a cross-vendor view, run as `command codex exec --sandbox read-only` from the repo root. If Codex is missing, exits non-zero, or returns nothing, C reruns as `how:how-critic` on Sonnet.

The verdict always names the model each critic actually ran on, including any fallback.

Notes:

- The first Codex run in an interactive session asks for Bash permission.
- When a newer Mythos ships, update `model:` in `agents/how-critic-mythos.md`. Until then, a retired ID just falls back to Fable.

## Differences from upstream

- Added Claude Code packaging (`.claude-plugin/`) and the four agents above.
- `SKILL.md` names these agents instead of Cursor's `generalPurpose` / `readonly` parameters and Cursor model names. Everything else in it, and all of `references/`, matches upstream.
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
│   ├── how-critic.md
│   └── how-critic-mythos.md
└── skills/
    └── how/
        ├── SKILL.md
        └── references/
            ├── explainer-prompt.md
            ├── explorer-prompt.md
            ├── critic-prompt.md
            └── critique-rubric.md
```

`SKILL.md` contains the top-level routing logic (simple vs. complex, explain vs. critique). The `references/` folder holds the prompt templates that the agent hands to each subagent, plus the critique rubric used during the critique pass.

## License

MIT
