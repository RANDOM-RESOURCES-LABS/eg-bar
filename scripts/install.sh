#!/bin/sh
# Install or update EG Bar from the latest GitHub release (macOS or Linux). Needs `gh` signed in (private repo).
#   scripts/install.sh              latest release
#   scripts/install.sh v2.0.0       a given release
#   scripts/install.sh --local      the build in dist/ (after: uv run pyinstaller packaging/egbar.spec)
# macOS: replaces ~/Applications/EG Bar.app (any older EG Bar, the Swift one too) and the LaunchAgent com.eg.egbar.
# Only one EG Bar stays on the computer: the old copy is kept only until the new one is in place, and --local moves
# the build out of dist/. Starts at login, restarts after a crash, stays quit on Quit. To go back: install.sh vX.Y.Z.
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
    mv "$HERE/dist/EG Bar.app" "$NEW/EG Bar.app"  # moved, not copied: no second EG Bar left in dist/
    rm -rf "$HERE/dist/egbar"  # the unbundled build the app was made from: another runnable copy
  else
    ditto -x -k "$SRC" "$NEW"
  fi
  [ -x "$NEW/EG Bar.app/Contents/MacOS/EGBar" ] || { echo "The download does not hold EG Bar.app; nothing changed." >&2; exit 1; }
  xattr -dr com.apple.quarantine "$NEW/EG Bar.app" 2>/dev/null || true
  codesign --force --deep --sign - "$NEW/EG Bar.app"
  launchctl bootout "gui/$(id -u)/com.eg.egbar" 2>/dev/null || true
  pkill -x EGBar 2>/dev/null || true
  mkdir -p "$HOME/Applications" "$HOME/Library/LaunchAgents"
  [ -d "$APP" ] && mv "$APP" "$WORK/old.app"  # removed with $WORK once the new copy is in place
  if ! mv "$NEW/EG Bar.app" "$APP"; then
    [ -d "$WORK/old.app" ] && mv "$WORK/old.app" "$APP"
    echo "The new EG Bar could not be put in place; the old one is back." >&2; exit 1
  fi
  rm -rf "$APP.previous" "$HOME/Applications/EG Bar 1.app"  # copies older installers kept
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
  echo "EG Bar installed in $APP and running (the only copy on this computer)."
else
  DEST="$HOME/.local/share/egbar"
  NEW="$WORK/new"
  mkdir -p "$NEW"
  if [ "$SRC" = "local" ]; then mv "$HERE/dist/egbar" "$NEW/egbar"; else tar -xzf "$SRC" -C "$NEW"; fi
  [ -x "$NEW/egbar/egbar" ] || { echo "The download does not hold egbar; nothing changed." >&2; exit 1; }
  pkill -x egbar 2>/dev/null || true
  [ -d "$DEST" ] && mv "$DEST" "$WORK/old"  # removed with $WORK once the new copy is in place
  mkdir -p "$(dirname "$DEST")" "$HOME/.local/bin" "$HOME/.config/autostart"
  if ! mv "$NEW/egbar" "$DEST"; then
    [ -d "$WORK/old" ] && mv "$WORK/old" "$DEST"
    echo "The new EG Bar could not be put in place; the old one is back." >&2; exit 1
  fi
  rm -rf "$DEST.previous"  # a copy older installers kept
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
