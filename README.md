# JARVIS

A futuristic personal AI assistant built on [OpenJarvis](https://github.com/open-jarvis/OpenJarvis),
powered by Claude. Give it a command — design a landing page, build an app,
research a topic, fix a bug — and it plans, uses tools (files, shell, code,
web, browser, git), verifies the result and reports back.

## Files

- `jarvis/SOUL.md` — JARVIS's personality and working rules.
- `jarvis/config.toml` — OpenJarvis config: Claude model, orchestrator agent, tools.
- `install.sh` — installs OpenJarvis and applies the two files above.

## Install

```bash
git clone https://github.com/singhrachit6161-collab/jarvis-ai.git
cd jarvis-ai
bash install.sh
export ANTHROPIC_API_KEY=sk-ant-...   # from console.anthropic.com
jarvis
```

One-off commands:

```bash
jarvis ask -y "Design a futuristic landing page for a coffee shop as index.html"
```

`-y` lets JARVIS run tools that need approval (like shell commands) without asking.

## Customize

- Personality: edit `jarvis/SOUL.md`, then re-run `install.sh`.
- Model: in `jarvis/config.toml`, `default_model = "claude-opus-5-5"` (most capable)
  or `"claude-sonnet-5-5"` (cheaper).
- Free local model instead: install [Ollama](https://ollama.com), `ollama pull qwen3.5:4b`,
  and set `[engine] default = "ollama"` and `default_model = "qwen3.5:4b"`.
  Small local models are much weaker at design and coding.
