#!/usr/bin/env sh
set -eu

REPOSITORY="${PORTBROKER_DASHBOARD_REPOSITORY:-https://raw.githubusercontent.com/tweakyourpc/portbroker-dashboard/main}"
INSTALL_DIR="${PORTBROKER_DASHBOARD_INSTALL_DIR:-${XDG_DATA_HOME:-"$HOME/.local/share"}/portbroker-dashboard}"

command -v python3 >/dev/null 2>&1 || {
  printf '%s\n' "python3 is required." >&2
  exit 1
}
command -v portbroker >/dev/null 2>&1 || {
  printf '%s\n' "portbroker is required: https://github.com/tweakyourpc/portbroker" >&2
  exit 1
}
command -v curl >/dev/null 2>&1 || {
  printf '%s\n' "curl is required." >&2
  exit 1
}

mkdir -p "$INSTALL_DIR"
curl -fsSL "$REPOSITORY/server.py" -o "$INSTALL_DIR/server.py"
curl -fsSL "$REPOSITORY/dashboard.html" -o "$INSTALL_DIR/dashboard.html"
chmod +x "$INSTALL_DIR/server.py"

printf '%s\n' "Installed portbroker-dashboard in $INSTALL_DIR"
printf '%s\n' "Start it with:"
printf '%s\n' "PORT=\$(portbroker get --name portbroker-dashboard 2>/dev/null || portbroker alloc --name portbroker-dashboard --persistent) python3 \"$INSTALL_DIR/server.py\" --host 0.0.0.0 --port \"\$PORT\""
