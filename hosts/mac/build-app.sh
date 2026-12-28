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

/usr/bin/swiftc -warnings-as-errors -parse-as-library -O -framework AppKit -framework WebKit -framework Foundation \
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
mkdir -p "$IMAGEJ/helper-v2"
JAVAC_BIN=""
for cand in \
  "${LABARCHIVE_JAVAC:-}" \
  "$ROOT/构建/imagej/jdk-21/Contents/Home/bin/javac" \
  "$HOME/Library/Application Support/craft-anything/engines/jdk/Home/bin/javac" \
  "$(command -v javac 2>/dev/null || true)"; do
  if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -version >/dev/null 2>&1; then
    JAVAC_BIN="$cand"
    break
  fi
done
if [ -n "$JAVAC_BIN" ]; then
  "$JAVAC_BIN" --release 21 -Xlint:all -Werror -cp "$IMAGEJ/ij-1.54p.jar:$IMAGEJ/helper" -d "$IMAGEJ/helper-v2" "$ROOT/runtime/imagej_v2/ImageJHelperV2.java"
elif [ -f "$ROOT/构建/imagej/helper-v2/ImageJHelperV2.class" ]; then
  ditto "$ROOT/构建/imagej/helper-v2" "$IMAGEJ/helper-v2"
else
  echo "No working JDK 21 javac found to compile ImageJHelperV2.java" >&2
  exit 3
fi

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
  <key>CFBundleShortVersionString</key><string>0.8.6</string>
  <key>CFBundleVersion</key><string>62</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIconName</key><string>AppIcon</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

cat > "$RES/build-provenance.json" <<'JSON'
{"task":"V0.8.6-P2","wave":"V086-P2","source":"offline-local-worktree","runtime":"python3","ui":"V0.8.6","auditClearance":"P2-01..07 + Wave 2 P1-01..P1-08 + P1-10..P1-14 + P1-17 + P1-19 + P2-02 + P2-04 (n<2 None Dispersion & Honest Methods Unit + European Decimal & Truncation Warnings & Full Multi-Sheet Expansion + Unlabeled Plate96 Tightening & Priority Timepoint & Sheet-Switch Refresh + WB Group Mismatch Warning & Per-Blot Housekeeping Isolation + Custom Analysis autoManaged Preservation + Strict Same-Sample Wound Baseline + Non-Reusable Transwell Manual IDs & Stale-Param Auto-Recount & ok=False Guard + Float32 Range Provenance & HSB On-Disk SHA-256 Guard & Honest AOD Label + Honest Partial-Failure Multi-Step Import/Send + Unified Cmd+S Flush & Accurate Save Indicator & Native pendingWrites + Corrupted cck8_session.json Backup & Atomic fsync Write + CCK-8 Project Epoch Guard & Color Sanitization + Cloud Sync Pull Auto-Reload & tx Exclusion + Multi-Sheet IPC De-Duplication <2MiB & Oversized Frame Recovery + Narrow-Viewport Full-Height CCK-8 Rail & Focus/Scroll Preservation & High-Contrast Dark Mode + Unified Format List & Separate SVG px vs PNG/PDF mm Units)","imageEngine":"ImageJ1 1.54p (High-Res 20MP+ Safe -Xmx1024m/UIElement + 64MB Pixel-Budget LRU Cache + Zero-Duplicate ROI-Cropped EDM Watershed + Streaming Temp-File Native Transfer + 32-bit Float TIFF Range Provenance & ImageIO/sips Fallback + Automatic JVM OOM Recovery + Idle Hibernation + Brightfield darkObjects Default + HSB Color Threshold Stain Area % via ColorProcessor.getHSBStack + RankFilters.MEDIAN + ParticleAnalyzer)","experimentHub":"Experiment-Centric Project Hub (WB / Wound / Transwell / IF-IHC / CCK-8 / Multi-Excel / Prism Center) + Focused Topbar Navigator","cck8Engine":"Multi-File & Multi-Sheet Excel/CSV/TSV Importer (openpyxl dual streaming views + reset_dimensions for real microplate <dimension ref=A1/>) + Smart Culture Timepoint Extraction + Interactive 96-Well Plate Mapper + Per-Plate Blank Subtraction + Viability / Multi-Timepoint Proliferation Mean±SD Grouped Line & Bar / SciPy 4PL IC50 + Universal Multi-Spreadsheet Prism Merger","prismEngine":"Prism9 Apex + Pack1 Ergonomics + Deep UI Slimming + UX Bugfix & Popover Audit + Universal Multi-Excel/CSV Importer + Grouped Line Mean±SD Curves","updater":"GitHub Releases Auto-Update + Native URLSession Progress + SHA-256/Codesign Verify + Atomic RENAME_SWAP + Trust Summary Card","wbProfile":"SciPy Theil-Sen deskew + ImageJ1 rotation + full-field focus + bound Prism resync + Unified Slim WB Header + Compact Single-Row Order Rail + Zero-Repeat Inline Marker/Exclude Buttons + Header Zoom/Help + Rolling Ball BackgroundSubtracter + Invert LUT + Cmd+V Clipboard Image Paste + Dark-Safe #172033 SVG Copy","quant":"Pixel-Exact Threshold Mask Alignment (<=1px) + Clean Records Table + Rock-Solid Fixed Split Spatial Canvas + Interactive Scale-Line Calibration + Transwell Single-Cell & Crystal-Violet HSB Stain Area % + One-Click Send to Prism","hostHardening":"Native Multi-File Data Panel (host.importDataFiles) + Drag-Drop Excel/CSV (__dataFilesDropped) + Smart Cmd+V Step1 Image Paste + Serial-Queue Timeout Safety + Oversized JSONL Recovery + 2MiB Log Rotation + Auto-Save Close Guard + Drag-Folder-to-Open","export":"Unified Export Menu + Methods/Legend Copy + Separate SVG px vs PNG/PDF mm Units + Transparent SVG/PNG/PDF + White-Paper Context Menu + Native Vector & Bitmap Clipboard","table":"Universal Multi-Excel/CSV Import + Seamless In-Chart Text Edit + Direct Canvas Manipulation + Excel-Grade Continuous Grid + Single Bottom Bar Live Selection Stats","rotation":"ImageProcessor.rotate(double) + native channel"}
JSON

/usr/bin/codesign --force --deep --sign - --timestamp=none "$APP"
/usr/bin/codesign --verify --strict --deep --verbose=2 "$APP"

if [ -e "$OUTPUT" ]; then
  if [ ! -f "$OUTPUT/Contents/Resources/build-provenance.json" ] || \
    ! /usr/bin/grep -Eq '"task":"(V0[.]8[.]6-P2|V0[.]8[.]5-WB-PRISM|V0[.]8[.]4-AUDIT-P1-CLEARANCE|V0[.]8[.]3-AUDIT-P0-CLEARANCE|V0[.]8[.]2-REALLAB-CCK8-TRANSWELL-PARITY|V0[.]8[.]1-IMAGEJ-HIGHRES-OOM-FIX|V0[.]8[.]0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE|V0[.]7[.]6-UX-BUGFIX-AND-POPOVER-AUDIT|V0[.]7[.]5-DEEP-UI-SLIMMING|V0[.]7[.]4-UI-MENU-DECLUTTER|V0[.]7[.]3-DAILY-ERGONOMICS-PACK|V0[.]7[.]2-POLISH-DARK-HOST-HARDEN|V0[.]7[.]1-PRISM-APEX-POLISH|V0[.]7[.]0-STEP1-QUANT-OVERHAUL|V0[.]6[.]3-GITHUB-AUTO-UPDATE|V0[.]6[.]2-PRISM-SCI-UPGRADE|V0[.]6[.]1-PRISM-FIX|V0[.]6[.]0-PURE-MEASUREMENT-STUDIO|V0[.]5[.]2-BLIND-POLISH|V0[.]5[.]1-UX-CLARITY|V0[.]5[.]0-CLOUD-SYNC|V0[.]4[.]4-APP-ICON|V0[.]4[.]3-EXPORT-FIX|V0[.]4[.]2-SCI-PRISM-LOOK|V0[.]4[.]1-FIT-LEGEND-FONT|V0[.]4[.]0-PRISM9-STUDIO|V0[.]3[.]1-AUTH-IMAGEJ|V0[.]3[.]0-AUTH-STATS|V0[.]2[.]2-PEAK-FIX|V0[.]2[.]1-PEAK-UX-THUMB|V0[.]2[.]0-DIRECT-UX|V0[.]1[.]2-PEAK-ALIGN|V0[.]1[.]1-PERF-PEAK|V0[.]1-RELEASE|MAC-APP-(0([123]|3B|4A|5|5A|6|7|8|9|9A)|1[01][AB]?|12[ABC]?|13))"' "$OUTPUT/Contents/Resources/build-provenance.json"; then
    echo "Refusing to replace an application without this task's provenance: $OUTPUT" >&2
    exit 4
  fi
  rm -rf "$OUTPUT"
fi
mv "$APP" "$OUTPUT"
touch "$OUTPUT"
/usr/bin/codesign --verify --strict --deep --verbose=2 "$OUTPUT"
echo "APP_PATH=$OUTPUT"
