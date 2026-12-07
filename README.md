# How — a Cursor skill for explaining codebases

A Cursor plugin that adds the `/how` skill: ask how a subsystem, feature, or flow works, and the agent produces a clear architectural explanation at the level of a senior engineer onboarding onto a new area.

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

## Claude Code

This fork also works as a Claude Code plugin. Add the marketplace and install:

```text
/plugin marketplace add xuanji86/how
/plugin install how@how
```

On Claude Code 2.1.275 or later this is one step: `/plugin install how --marketplace xuanji86/how`.

Then ask a "how does X work?" question and Claude picks the skill up, or call it explicitly with `/how:how <question>`. Ask it to critique the design to get the critique pass.

The plugin ships three read-only subagents (tools limited to Read, Grep, Glob):

- `how:how-explorer` (Sonnet) — parallel exploration for complex questions
- `how:how-explainer` (Opus) — single-pass explain for simple questions, synthesis for complex ones
- `how:how-critic` (Opus by default) and `how:how-critic-mythos` (pinned to Mythos) — critique pass; Critic A runs on Opus, Critic B on Mythos (falls back to Fable, then Sonnet)

Critic C runs through the [Codex CLI](https://github.com/openai/codex) (`codex exec --sandbox read-only`) for a cross-vendor view. If Codex is not installed or fails, it falls back to `how:how-critic` on Sonnet and the verdict says so.

To try a local checkout without installing: `claude --plugin-dir /path/to/how`.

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
│   └── how-critic.md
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
