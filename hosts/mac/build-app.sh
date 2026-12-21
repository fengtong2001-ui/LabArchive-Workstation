#!/bin/sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
DEFAULT_OUTPUT="$ROOT/构建/mac-app/实验档案工作站.app"
OUTPUT=${1:-$DEFAULT_OUTPUT}
case "$OUTPUT" in
  /*) ;;
  *) OUTPUT="$ROOT/$OUTPUT" ;;
esac
PARENT=$(dirname -- "$OUTPUT")
mkdir -p "$PARENT"
TMP_ROOT=$(mktemp -d "${TMPDIR:-/tmp}/labarchive-mac-app.XXXXXX")
trap 'rm -rf "$TMP_ROOT"' EXIT HUP INT TERM
APP="$TMP_ROOT/实验档案工作站.app"
CONTENTS="$APP/Contents"
RES="$CONTENTS/Resources"
RUNTIME="$RES/AppRuntime"
WEB="$RES/Web"
IMAGEJ="$RES/ImageJ"
mkdir -p "$CONTENTS/MacOS" "$RUNTIME" "$WEB" "$IMAGEJ"

/usr/bin/swiftc -parse-as-library -O -framework AppKit -framework WebKit -framework Foundation \
  -framework CryptoKit "$ROOT/hosts/mac/HostApp.swift" "$ROOT/hosts/mac/JSONLineReader.swift" \
  "$ROOT/hosts/mac/ClipboardWriter.swift" \
  -o "$CONTENTS/MacOS/ExperimentArchiveWorkstation"

for package in core editors adapters contracts workers shell demo; do
  ditto "$ROOT/$package" "$RUNTIME/$package"
done
mkdir -p "$RUNTIME/hosts"
cp "$ROOT/hosts/__init__.py" "$RUNTIME/hosts/__init__.py"
ditto "$ROOT/hosts/fileio" "$RUNTIME/hosts/fileio"
ditto "$ROOT/runtime" "$RUNTIME/runtime"
find "$RUNTIME" -type d -name __pycache__ -prune -exec rm -rf {} +
ditto "$ROOT/hosts/mac/web" "$WEB"
cp "$ROOT/docs/workstation/ui/v2.6-unified/unified-theme.css" "$WEB/unified-theme.css"
cp "$ROOT/docs/workstation/ui/v2.6-unified/design-tokens.json" "$WEB/design-tokens.json"
cp "$ROOT/docs/workstation/ui/v2.9-prism-ux/prism-ux-v2.9.css" "$WEB/prism-ux-v2.9.css"
ditto "$ROOT/构建/imagej/jre-21" "$IMAGEJ/jre-21"
cp "$ROOT/构建/imagej/ij-1.54p.jar" "$IMAGEJ/ij-1.54p.jar"
ditto "$ROOT/构建/imagej/helper" "$IMAGEJ/helper"

cat > "$CONTENTS/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>zh_CN</string>
  <key>CFBundleExecutable</key><string>ExperimentArchiveWorkstation</string>
  <key>CFBundleIdentifier</key><string>org.labarchive.workstation</string>
  <key>CFBundleName</key><string>实验档案工作站</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>0.2.0</string>
  <key>CFBundleVersion</key><string>26</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$RES/build-provenance.json" <<'JSON'
{"task":"V0.2.0-DIRECT-UX","source":"offline-local-worktree","runtime":"python3","ui":"V0.2.0","imageEngine":"ImageJ1 1.54p","wbProfile":"Zero-Flash Rotation + Peak Draggable Big ROI Box + Group Chip Inline Rename + Right-Click Pan & Nested Menu + 0ms Optimistic Box Edits","export":"Unified Export Menu + White-Paper Context Menu + Native Vector(PDF+SVG+PNG) & Bitmap(PNG+TIFF+pHYs) Clipboard","table":"Seamless In-Chart Text Edit + Direct Canvas Manipulation + Excel-Grade Continuous Grid","rotation":"PIL/numpy fast bilinear (fallback sips/pure-py) + box preservation + offscreen decode"}
JSON

/usr/bin/codesign --force --deep --sign - --timestamp=none "$APP"
/usr/bin/codesign --verify --strict --deep --verbose=2 "$APP"

if [ -e "$OUTPUT" ]; then
  if [ ! -f "$OUTPUT/Contents/Resources/build-provenance.json" ] || \
    ! /usr/bin/grep -Eq '"task":"(V0[.]2[.]0-DIRECT-UX|V0[.]1[.]2-PEAK-ALIGN|V0[.]1[.]1-PERF-PEAK|V0[.]1-RELEASE|MAC-APP-(0([123]|3B|4A|5|5A|6|7|8|9|9A)|1[01][AB]?|12[ABC]?|13))"' "$OUTPUT/Contents/Resources/build-provenance.json"; then
    echo "Refusing to replace an application without this task's provenance: $OUTPUT" >&2
    exit 4
  fi
  rm -rf "$OUTPUT"
fi
mv "$APP" "$OUTPUT"
/usr/bin/codesign --verify --strict --deep --verbose=2 "$OUTPUT"
echo "APP_PATH=$OUTPUT"
