#!/usr/bin/env sh
# setup-deps.sh: report what this skill needs. It installs nothing.
#
# Usage: scripts/setup-deps.sh [--check]

set -u

missing=0
have() { command -v "$1" >/dev/null 2>&1; }
check() {
  if have "$1"; then
    echo "$1   ok"
  else
    echo "$1   MISSING. macOS: $2. Debian or Ubuntu: $3"
    missing=1
  fi
}

check node "brew install node" "apt install nodejs"
check ffmpeg "brew install ffmpeg" "apt install ffmpeg"
check ffprobe "brew install ffmpeg" "apt install ffmpeg"
check npx "brew install node" "apt install npm"

if have node; then
  major=$(node -p 'process.versions.node.split(".")[0]')
  if [ "$major" -lt 18 ]; then
    echo "node is too old: need 18 or newer, found $major"
    missing=1
  fi
fi

exit "$missing"
