#!/bin/sh
# Install or update EG Bar from the latest GitHub release (macOS or Linux). Needs `gh` signed in (private repo).
#   scripts/install.sh              latest release
#   scripts/install.sh v2.0.0       a given release
#   scripts/install.sh --local      the build in dist/ (after: uv run pyinstaller packaging/egbar.spec)
# macOS: replaces ~/Applications/EG Bar.app (old copy kept as "EG Bar.app.previous") and the LaunchAgent
# com.eg.egbar, so it also replaces the old Swift EG Bar. Starts at login, restarts after a crash, stays quit on Quit.
set -eu
REPO="RANDOM-RESOURCES-LABS/eg-bar"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

case "$(uname -s)" in
  Darwin) ASSET="EG-Bar-macos-x86_64.zip" ;;
  Linux) ASSET="EG-Bar-linux-x86_64.tar.gz" ;;
  *) echo "Use scripts/install.ps1 on Windows." >&2; exit 1 ;;
esac

if [ "${1:-}" = "--local" ]; then
  SRC="local"
else
  command -v gh >/dev/null || { echo "Install the GitHub CLI (gh) and sign in first." >&2; exit 1; }
  TAG="${1:-}"
  # shellcheck disable=SC2086
  gh release download $TAG --repo "$REPO" --pattern "$ASSET" --pattern SHA256SUMS --dir "$WORK"
  (cd "$WORK" && grep " $ASSET\$" SHA256SUMS | shasum -a 256 -c -) || { echo "Checksum does not match; nothing changed." >&2; exit 1; }
  SRC="$WORK/$ASSET"
fi

if [ "$(uname -s)" = "Darwin" ]; then
  APP="$HOME/Applications/EG Bar.app"
  AGENT="$HOME/Library/LaunchAgents/com.eg.egbar.plist"
  NEW="$WORK/new"
  mkdir -p "$NEW"
  if [ "$SRC" = "local" ]; then
    ditto "$HERE/dist/EG Bar.app" "$NEW/EG Bar.app"
  else
    ditto -x -k "$SRC" "$NEW"
  fi
  [ -x "$NEW/EG Bar.app/Contents/MacOS/EGBar" ] || { echo "The download does not hold EG Bar.app; nothing changed." >&2; exit 1; }
  xattr -dr com.apple.quarantine "$NEW/EG Bar.app" 2>/dev/null || true
  codesign --force --deep --sign - "$NEW/EG Bar.app"
  launchctl bootout "gui/$(id -u)/com.eg.egbar" 2>/dev/null || true
  pkill -x EGBar 2>/dev/null || true
  mkdir -p "$HOME/Applications" "$HOME/Library/LaunchAgents"
  if [ -d "$APP" ]; then
    OLDV="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist" 2>/dev/null || echo 0)"
    case "$OLDV" in
      2.*) # an earlier EG Bar 2: keep it as the one previous copy
        rm -rf "$APP.previous"; mv "$APP" "$APP.previous" ;;
      *) # the Swift EG Bar: kept once as "EG Bar 1.app", never overwritten
        if [ -d "$HOME/Applications/EG Bar 1.app" ]; then mv "$APP" "$WORK/old-swift.app"; else mv "$APP" "$HOME/Applications/EG Bar 1.app"; fi ;;
    esac
  fi
  mv "$NEW/EG Bar.app" "$APP"
  cat > "$AGENT" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.eg.egbar</string>
  <key>ProgramArguments</key><array><string>$APP/Contents/MacOS/EGBar</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ProcessType</key><string>Interactive</string>
</dict></plist>
PLIST
  launchctl bootstrap "gui/$(id -u)" "$AGENT"
  echo "EG Bar installed in $APP and running (the copy before it is kept as EG Bar.app.previous)."
else
  DEST="$HOME/.local/share/egbar"
  NEW="$WORK/new"
  mkdir -p "$NEW"
  if [ "$SRC" = "local" ]; then cp -R "$HERE/dist/egbar" "$NEW/egbar"; else tar -xzf "$SRC" -C "$NEW"; fi
  [ -x "$NEW/egbar/egbar" ] || { echo "The download does not hold egbar; nothing changed." >&2; exit 1; }
  pkill -x egbar 2>/dev/null || true
  if [ -d "$DEST" ]; then rm -rf "$DEST.previous"; mv "$DEST" "$DEST.previous"; fi
  mkdir -p "$(dirname "$DEST")" "$HOME/.local/bin" "$HOME/.config/autostart"
  mv "$NEW/egbar" "$DEST"
  ln -sf "$DEST/egbar" "$HOME/.local/bin/egbar"
  ICON_SRC="$(find "$DEST" -maxdepth 2 -name egbar.png -print -quit)"
  if [ -n "$ICON_SRC" ]; then
    mkdir -p "$HOME/.local/share/icons/hicolor/256x256/apps"
    cp "$ICON_SRC" "$HOME/.local/share/icons/hicolor/256x256/apps/egbar.png"
  fi
  sed "s|^Exec=.*|Exec=$DEST/egbar|" "$HERE/packaging/linux/egbar.desktop" 2>/dev/null > "$HOME/.config/autostart/egbar.desktop" \
    || printf '[Desktop Entry]\nType=Application\nName=EG Bar\nExec=%s/egbar\nTerminal=false\n' "$DEST" > "$HOME/.config/autostart/egbar.desktop"
  nohup "$DEST/egbar" >/dev/null 2>&1 &
  echo "EG Bar installed in $DEST and running (starts at login)."
fi
