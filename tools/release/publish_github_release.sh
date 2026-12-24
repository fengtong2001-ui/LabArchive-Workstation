#!/bin/bash
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
app="$root/构建/mac-app/实验档案工作站.app"
repo=fengtong2001-ui/LabArchive-Workstation
out="$root/构建/releases"
tag= notes= dry=0
while (( $# )); do
    case "$1" in
        --tag) tag=$2; shift 2 ;;
        --app) app=$2; shift 2 ;;
        --notes-file) notes=$2; shift 2 ;;
        --repo) repo=$2; shift 2 ;;
        --out-dir) out=$2; shift 2 ;;
        --dry-run) dry=1; shift ;;
        *) echo "未知参数 $1" >&2; exit 2 ;;
    esac
done
[[ "$repo" =~ ^[A-Za-z0-9_][A-Za-z0-9._-]*/[A-Za-z0-9_][A-Za-z0-9._-]*$ ]] || exit 2
[[ -z "$notes" || -f "$notes" ]] || { echo "找不到发布说明" >&2; exit 2; }
export PYTHONPATH="$root" PYTHONDONTWRITEBYTECODE=1
python3 -c 'from runtime.app_updater import validate_app, Path, sys
validate_app(Path(sys.argv[1]).resolve(), sys.argv[2])' "$app" "$tag"
mkdir -p "$out"
out=$(cd "$out" && pwd)
tmp=$(mktemp -d "$out/.release.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
name="LabArchive-Workstation-$tag-macOS.zip"
/usr/bin/ditto -c -k --sequesterRsrc --keepParent "$app" "$tmp/$name"
python3 -c 'from runtime.app_updater import scan_zip, sys
scan_zip(sys.argv[1])' "$tmp/$name"
(cd "$tmp" && /usr/bin/shasum -a 256 "$name" > SHA256SUMS.txt && /usr/bin/shasum -a 256 -c SHA256SUMS.txt)
mv "$tmp/$name" "$tmp/SHA256SUMS.txt" "$out/"
printf '%s\n' "$repo $tag" "$out/$name" "$out/SHA256SUMS.txt"
cat "$out/SHA256SUMS.txt"
if (( dry )); then echo "dry-run 完成"; exit 0; fi
[[ -n "$notes" ]] || { echo "发布需要 --notes-file" >&2; exit 2; }
if gh release view "$tag" --repo "$repo" >/dev/null 2>&1; then
    echo "Release 已存在，拒绝覆盖" >&2
    exit 1
fi
gh release create "$tag" "$out/$name" "$out/SHA256SUMS.txt" --repo "$repo" --notes-file "$notes"
