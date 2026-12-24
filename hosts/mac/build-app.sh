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
cp "$ROOT/hosts/mac/assets/AppIcon.icns" "$RES/AppIcon.icns"
cp "$ROOT/docs/workstation/ui/v2.6-unified/unified-theme.css" "$WEB/unified-theme.css"
cp "$ROOT/docs/workstation/ui/v2.6-unified/design-tokens.json" "$WEB/design-tokens.json"
cp "$ROOT/docs/workstation/ui/v2.9-prism-ux/prism-ux-v2.9.css" "$WEB/prism-ux-v2.9.css"
ditto "$ROOT/构建/imagej/jre-21" "$IMAGEJ/jre-21"
cp "$ROOT/构建/imagej/ij-1.54p.jar" "$IMAGEJ/ij-1.54p.jar"
ditto "$ROOT/构建/imagej/helper" "$IMAGEJ/helper"
mkdir -p "$ROOT/构建/imagej/helper-v2"
"$ROOT/构建/imagej/jdk-21/Contents/Home/bin/javac" --release 21 -cp "$IMAGEJ/ij-1.54p.jar:$IMAGEJ/helper" -d "$ROOT/构建/imagej/helper-v2" "$ROOT/runtime/imagej_v2/ImageJHelperV2.java"
ditto "$ROOT/构建/imagej/helper-v2" "$IMAGEJ/helper-v2"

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
  <key>CFBundleShortVersionString</key><string>0.6.3</string>
  <key>CFBundleVersion</key><string>42</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIconName</key><string>AppIcon</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$RES/build-provenance.json" <<'JSON'
{"task":"V0.6.3-GITHUB-AUTO-UPDATE","source":"offline-local-worktree","runtime":"python3","ui":"V0.6.3","imageEngine":"ImageJ1 1.54p","prismEngine":"Prism9 7-Layer Studio + Contingency/Welch/Assumptions/4PL-CI/Mean-SD-N + 4-Tab Compact Inspector + Equalize Figure Layout","updater":"GitHub Releases Auto-Update + Native URLSession Progress + SHA-256/Codesign Verify + Atomic RENAME_SWAP","wbProfile":"Unified Zoomable Peak/Box Canvas + Unclipped Hint Bar + Clean Draw Mode + Compact Drawer Toggle + Hover Thumbnail Picker","export":"Unified Export Menu + White-Paper Context Menu + Native Vector(PDF 1pt+SVG+PNG) & Bitmap(PNG+TIFF+pHYs) Clipboard","table":"Seamless In-Chart Text Edit + Direct Canvas Manipulation + Excel-Grade Continuous Grid + Column Drag Reorder","rotation":"ImageProcessor.rotate(double) + native channel"}
JSON

/usr/bin/codesign --force --deep --sign - --timestamp=none "$APP"
/usr/bin/codesign --verify --strict --deep --verbose=2 "$APP"

if [ -e "$OUTPUT" ]; then
  if [ ! -f "$OUTPUT/Contents/Resources/build-provenance.json" ] || \
    ! /usr/bin/grep -Eq '"task":"(V0[.]6[.]3-GITHUB-AUTO-UPDATE|V0[.]6[.]2-PRISM-SCI-UPGRADE|V0[.]6[.]1-PRISM-FIX|V0[.]6[.]0-PURE-MEASUREMENT-STUDIO|V0[.]5[.]2-BLIND-POLISH|V0[.]5[.]1-UX-CLARITY|V0[.]5[.]0-CLOUD-SYNC|V0[.]4[.]4-APP-ICON|V0[.]4[.]3-EXPORT-FIX|V0[.]4[.]2-SCI-PRISM-LOOK|V0[.]4[.]1-FIT-LEGEND-FONT|V0[.]4[.]0-PRISM9-STUDIO|V0[.]3[.]1-AUTH-IMAGEJ|V0[.]3[.]0-AUTH-STATS|V0[.]2[.]2-PEAK-FIX|V0[.]2[.]1-PEAK-UX-THUMB|V0[.]2[.]0-DIRECT-UX|V0[.]1[.]2-PEAK-ALIGN|V0[.]1[.]1-PERF-PEAK|V0[.]1-RELEASE|MAC-APP-(0([123]|3B|4A|5|5A|6|7|8|9|9A)|1[01][AB]?|12[ABC]?|13))"' "$OUTPUT/Contents/Resources/build-provenance.json"; then
    echo "Refusing to replace an application without this task's provenance: $OUTPUT" >&2
    exit 4
  fi
  rm -rf "$OUTPUT"
fi
mv "$APP" "$OUTPUT"
touch "$OUTPUT"
/usr/bin/codesign --verify --strict --deep --verbose=2 "$OUTPUT"
echo "APP_PATH=$OUTPUT"
