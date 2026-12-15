# JARVIS

A futuristic personal AI assistant built on [OpenJarvis](https://github.com/open-jarvis/OpenJarvis),
powered by Google Gemini (or Claude). Give it a command — design a landing page, build an app,
research a topic, fix a bug — and it plans, uses tools (files, shell, code,
web, browser, git), verifies the result and reports back.

## Files

- `jarvis/SOUL.md` — JARVIS's personality and working rules.
- `jarvis/config.toml` — OpenJarvis config: Gemini model, orchestrator agent, tools, ElevenLabs voice.
- `install.sh` — installs OpenJarvis and applies the two files above.

## Install

```bash
git clone https://github.com/singhrachit6161-collab/jarvis-ai.git
cd jarvis-ai
bash install.sh
export GEMINI_API_KEY=...             # from aistudio.google.com (or ANTHROPIC_API_KEY for Claude)
jarvis
```

One-off commands:

```bash
jarvis ask -y "Design a futuristic landing page for a coffee shop as index.html"
```

`-y` lets JARVIS run tools that need approval (like shell commands) without asking.

## Customize

- Personality: edit `jarvis/SOUL.md`, then re-run `install.sh`.
- Model: in `jarvis/config.toml`, `default_model = "gemini-2.5-flash"` works on Gemini's
  free tier. With billing enabled, `"gemini-pro-latest"` is stronger. For Claude, set
  `"claude-opus-5-5"` and `ANTHROPIC_API_KEY`.
- Free local model instead: install [Ollama](https://ollama.com), `ollama pull qwen3.5:4b`,
  and set `[engine] default = "ollama"` and `default_model = "qwen3.5:4b"`.
  Small local models are much weaker at design and coding.

## Voice

JARVIS speaks with ElevenLabs's free "George" voice with Hindi pronunciation (set in `[speech]` in
`jarvis/config.toml`; model and language via `ELEVENLABS_MODEL` / `ELEVENLABS_LANGUAGE`,
defaults `eleven_turbo_v2_5` / `hi`). Set `ELEVENLABS_API_KEY` to your ElevenLabs key, then ask e.g.
`jarvis ask -y "Say good morning out loud and save it as morning.mp3"`.
