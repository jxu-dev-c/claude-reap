#!/bin/bash
# Install or remove the claude-reap LaunchAgent (reaps idle claude, codex and agy sessions).
#
#   ./install.sh             copy bin/claude-reap to ~/.local/bin and (re)load the agent
#   ./install.sh --uninstall unload the agent and remove the installed copy
#
# The script is copied rather than symlinked: launchd jobs are not allowed to
# read ~/Documents (macOS privacy protection), so the agent runs the copy.
# Re-run this after editing bin/claude-reap.
set -euo pipefail

LABEL="com.jasonxu.claude-reap"
SRC="$(cd "$(dirname "$0")" && pwd)/bin/claude-reap"
BIN="$HOME/.local/bin/claude-reap"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/claude-reap.log"
INTERVAL="${CLAUDE_REAP_INTERVAL:-600}"
DOMAIN="gui/$(id -u)"

launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true

if [ "${1:-}" = "--uninstall" ]; then
  rm -f "$PLIST" "$BIN"
  echo "Removed $LABEL. State kept in ~/.local/state/claude-reap (delete it if you like)."
  exit 0
fi

mkdir -p "$(dirname "$BIN")" "$(dirname "$PLIST")" "$(dirname "$LOG")"
install -m 755 "$SRC" "$BIN"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>$BIN</string>
    <string>check</string>
  </array>
  <key>WorkingDirectory</key><string>$HOME</string>
  <key>StartInterval</key><integer>$INTERVAL</integer>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>LowPriorityIO</key><true/>
  <key>StandardOutPath</key><string>$LOG</string>
  <key>StandardErrorPath</key><string>$LOG</string>
</dict>
</plist>
EOF

launchctl bootstrap "$DOMAIN" "$PLIST"
echo "Loaded $LABEL (every ${INTERVAL}s). Mode: $("$BIN" mode). Log: $LOG"
