#!/bin/sh
# Checks what easyorders-theme needs: Node 22+ (WebSocket built in) and Chrome or Chromium for previews and audits.
# Prints install hints; installs nothing.
ok=0
if command -v node >/dev/null 2>&1; then
  major=$(node -p 'process.versions.node.split(".")[0]')
  if [ "$major" -ge 22 ]; then echo "node $(node -v): ok"; else echo "node $(node -v): too old for previews (need 22+). Builds still work on 18+."; ok=1; fi
else
  echo "node: missing. macOS: brew install node   Debian/Ubuntu: see https://nodejs.org (NodeSource)"; ok=1
fi
found=""
for c in "$CHROME_PATH" "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" "/Applications/Chromium.app/Contents/MacOS/Chromium" /usr/bin/google-chrome /usr/bin/google-chrome-stable /usr/bin/chromium /usr/bin/chromium-browser; do
  [ -n "$c" ] && [ -x "$c" ] && found="$c" && break
done
if [ -n "$found" ]; then echo "chrome: $found"; else echo "chrome: missing (needed for probe and audit). macOS: install Google Chrome   Debian/Ubuntu: sudo apt install chromium   or set CHROME_PATH"; ok=1; fi
exit $ok
