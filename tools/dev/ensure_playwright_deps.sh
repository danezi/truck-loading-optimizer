#!/usr/bin/env sh
# Install the Linux system libraries that Playwright's Chromium needs, only when they are missing
# (plan step P0.11: the quick start must work from a clean clone).
#
# Windows and macOS need nothing. The devcontainer and CI install the libraries themselves; on a
# plain Linux or WSL2 machine this runs once, with sudo, and says so before asking for a password.
set -eu

[ "$(uname -s)" = "Linux" ] || exit 0

browsers="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/.cache/ms-playwright}"
shell=$(find "$browsers" -type f -name chrome-headless-shell 2>/dev/null | head -n 1)
if [ -z "$shell" ]; then
  echo "Playwright Chromium is not installed; run 'make setup' first." >&2
  exit 1
fi

# The binary exits with 127 when a shared library is missing.
if "$shell" --version >/dev/null 2>&1; then
  exit 0
fi

echo "Chromium needs Linux system libraries for the end-to-end tests; installing them (apt)."
if [ "$(id -u)" -eq 0 ]; then
  pnpm --filter @tlo/web exec playwright install-deps chromium
else
  echo "This step uses sudo and may ask for your password."
  sudo env "PATH=$PATH" pnpm --filter @tlo/web exec playwright install-deps chromium
fi
