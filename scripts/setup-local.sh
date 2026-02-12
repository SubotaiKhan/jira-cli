#!/usr/bin/env bash
set -euo pipefail

PATH_LINE='export PATH="$HOME/.local/bin:$PATH"'

SCRIPT_SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SCRIPT_SOURCE" ]; do
  SCRIPT_DIR="$(cd -P "$(dirname "$SCRIPT_SOURCE")" && pwd)"
  SCRIPT_SOURCE="$(readlink "$SCRIPT_SOURCE")"
  [[ "$SCRIPT_SOURCE" != /* ]] && SCRIPT_SOURCE="$SCRIPT_DIR/$SCRIPT_SOURCE"
done
SCRIPT_DIR="$(cd -P "$(dirname "$SCRIPT_SOURCE")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

LAUNCHER="$REPO_DIR/jira"
if [ ! -f "$LAUNCHER" ]; then
  echo "ERROR: launcher not found at $LAUNCHER" >&2
  exit 1
fi

chmod +x "$LAUNCHER"

INSTALL_DIR="$HOME/.local/bin"
mkdir -p "$INSTALL_DIR"
ln -sf "$LAUNCHER" "$INSTALL_DIR/jira"

add_path_line() {
  local profile="$1"
  touch "$profile"
  if ! grep -Fqx "$PATH_LINE" "$profile"; then
    printf "\n%s\n" "$PATH_LINE" >> "$profile"
    echo "Updated $profile"
  else
    echo "PATH already configured in $profile"
  fi
}

if [ -n "${ZSH_VERSION:-}" ]; then
  add_path_line "$HOME/.zshrc"
elif [ -n "${BASH_VERSION:-}" ]; then
  add_path_line "$HOME/.bashrc"
else
  add_path_line "$HOME/.zshrc"
  add_path_line "$HOME/.bashrc"
fi

echo
echo "Installed symlink: $INSTALL_DIR/jira -> $LAUNCHER"
echo "Open a new terminal, or run:"
echo "  export PATH=\"\$HOME/.local/bin:\$PATH\""
echo "Then test:"
echo "  jira --help"
