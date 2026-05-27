#!/usr/bin/env sh
# This standalone package has merged into portbroker.
# Existing installation commands are forwarded to the unified installer.
set -eu

INSTALLER_URL="https://raw.githubusercontent.com/tweakyourpc/portbroker/main/install.sh"
TMP_FILE="${TMPDIR:-/tmp}/portbroker-installer.$$"
trap 'rm -f "$TMP_FILE"' EXIT HUP INT TERM

printf '%s\n' "portbroker-dashboard has merged into portbroker; installing the unified bundle."
curl -fsSL "$INSTALLER_URL" -o "$TMP_FILE"
sh "$TMP_FILE" "$@"
