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
(cd "$OJ_DIR" && uv sync --extra inference-cloud --extra browser)

mkdir -p "$HOME/.openjarvis"
cp "$REPO_DIR/jarvis/config.toml" "$HOME/.openjarvis/config.toml"
cp "$REPO_DIR/jarvis/SOUL.md" "$HOME/.openjarvis/SOUL.md"

# `jarvis` on PATH, wherever you are.
BIN_DIR="$HOME/.local/bin"
mkdir -p "$BIN_DIR"
cat > "$BIN_DIR/jarvis" <<EOF
#!/usr/bin/env bash
exec uv run --quiet --project "$OJ_DIR" jarvis "\$@"
EOF
chmod +x "$BIN_DIR/jarvis"

echo "JARVIS installed. Set ANTHROPIC_API_KEY, then run: jarvis"
