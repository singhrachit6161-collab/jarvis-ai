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

## Web app (Vercel)

`web/` is a browser version of JARVIS for Vercel: a futuristic chat UI with mic input
(English-India or Hindi), spoken replies in the George + Hindi voice, and live previews
of HTML designs. `web/api/chat.js` calls Gemini, `web/api/speak.js` calls ElevenLabs.

Vercel project settings: Root Directory `web`, no framework, Node 22.x.
Environment variables: `GEMINI_API_KEY`, `ELEVENLABS_API_KEY`; optional `ACCESS_CODE`
(asks visitors for a code), `GEMINI_MODELS`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL`,
`ELEVENLABS_LANGUAGE`.

The web app chats and designs, but unlike the CLI it cannot run code or edit files.
