#!/usr/bin/env bash
# Installs OpenJarvis and applies the JARVIS persona/config from this repo.
# Usage: bash install.sh            (run from anywhere)
# Then set ANTHROPIC_API_KEY and run:  jarvis
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OJ_DIR="${OPENJARVIS_DIR:-$HOME/OpenJarvis}"

command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"

if [ ! -d "$OJ_DIR/.git" ]; then
  git clone --depth 1 https://github.com/open-jarvis/OpenJarvis.git "$OJ_DIR"
fi
(cd "$OJ_DIR" && uv sync --extra inference-cloud --extra inference-google --extra browser)

# Fix: Gemini can return a candidate with no parts (e.g. MAX_TOKENS); don't crash.
sed -i.bak 's/parts = getattr(candidates\[0\].content, "parts", \[\])$/parts = getattr(candidates[0].content, "parts", None) or []/' \
  "$OJ_DIR/src/openjarvis/engine/cloud.py"

# Let ElevenLabs take a language_code (ELEVENLABS_LANGUAGE, e.g. "hi") for an Indian accent.
grep -q ELEVENLABS_LANGUAGE "$OJ_DIR/src/openjarvis/speech/elevenlabs_tts.py" || \
  sed -i.bak 's/^\( *\)"model_id": model,$/&\n\1**({"language_code": os.environ["ELEVENLABS_LANGUAGE"]} if os.environ.get("ELEVENLABS_LANGUAGE") else {}),/' \
  "$OJ_DIR/src/openjarvis/speech/elevenlabs_tts.py"

mkdir -p "$HOME/.openjarvis"
cp "$REPO_DIR/jarvis/config.toml" "$HOME/.openjarvis/config.toml"
cp "$REPO_DIR/jarvis/SOUL.md" "$HOME/.openjarvis/SOUL.md"

# `jarvis` on PATH, wherever you are.
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/jarvis" <<EOF
#!/usr/bin/env bash
# In Claude cloud sessions the network proxy injects the real ElevenLabs key.
export ELEVENLABS_API_KEY="\${ELEVENLABS_API_KEY:-proxy-injected}"
# George voice + Hindi pronunciation = Indian-flavoured JARVIS.
export ELEVENLABS_MODEL="\${ELEVENLABS_MODEL:-eleven_turbo_v2_5}"
export ELEVENLABS_LANGUAGE="\${ELEVENLABS_LANGUAGE:-hi}"
exec uv run --quiet --project "$OJ_DIR" jarvis "\$@"
EOF
chmod +x "$BIN_DIR/jarvis"

echo "JARVIS installed. Set GEMINI_API_KEY (or ANTHROPIC_API_KEY), then run: jarvis"
