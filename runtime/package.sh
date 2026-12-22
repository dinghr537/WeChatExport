#!/bin/bash
# Local packaging only. No Developer ID credentials, notarization or upload.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
fetch=no
if [[ $# == 1 && $1 == --fetch ]]; then
    fetch=yes
elif [[ $# != 0 ]]; then
    echo "Usage: bash runtime/package.sh [--fetch]" >&2
    exit 2
fi
if [[ -z "${DEVELOPER_DIR:-}" && -d /Applications/Xcode.app/Contents/Developer ]]; then
    export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
fi
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
cache="${WX_RUNTIME_CACHE:-$root/build/runtime-cache}"
base="${WX_RELEASE_DIR:-$root/build}"
[[ "$base" == /* && ! -L "$base" ]] || exit 1
app="$base/WeChatExport.app"
[[ "$cache" == /* && ! -L build && ! -L "$app" && ! -L "$cache" && ! -L "$cache/layout" ]]
codesign --verify --deep --strict "$app"
[[ -x "$app/Contents/MacOS/WeChatEngine" && -x "$app/Contents/MacOS/WeChatMedia" ]]
info="$app/Contents/Info.plist"
version=$(plutil -extract CFBundleShortVersionString raw "$info")
number=$(plutil -extract CFBundleVersion raw "$info")
[[ "$version" =~ ^[0-9]+[.][0-9]+[.][0-9]+$ && "$number" =~ ^[0-9]+$ ]]
name="WeChatExport-$version-$number-arm64"
output="$base/$name"
if [[ -e "$output" || -L "$output" ]]; then
    echo "Packages already exist for this build. Move them aside first." >&2
    exit 1
fi
work=$(mktemp -d -t WXLocalInstaller)
mountpoint="$work/mounted"
active=0
cleanup() {
    if [[ "$active" == 1 ]]; then
        hdiutil detach -quiet "$mountpoint" || { echo "Could not eject temporary installer." >&2; return; }
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
export HOME="$work/home" TMPDIR="$work/tmp" CLANG_MODULE_CACHE_PATH="$work/modules"
mkdir -p "$HOME" "$TMPDIR" "$CLANG_MODULE_CACHE_PATH" "$cache/layout" "$work/files/.background" "$work/packages"
while read -r hash url || [[ -n "$hash" ]]; do
    file=${url##*/}
    wheel="$cache/layout/$file"
    [[ ! -L "$wheel" ]]
    if [[ ! -f "$wheel" ]]; then
        if [[ "$fetch" != yes ]]; then
            echo "Run bash runtime/package.sh --fetch once to prepare disk image tools." >&2
            exit 1
        fi
        curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 2 --max-time 90 -o "$work/$file" "$url"
        (cd "$work"; echo "$hash  $file" | shasum -a 256 -c -)
        mv -n "$work/$file" "$wheel"
    fi
    (cd "$cache/layout"; echo "$hash  $file" | shasum -a 256 -c -)
done < runtime/packaging.lock

title=$(plutil -extract CFBundleName raw "$info")
[[ "$title" == "微信聊天导出" && "$(plutil -extract CFBundleExecutable raw "$info")" == "WeChatExport" ]]
bundle="$title.app"
check_app() {
    codesign --verify --deep --strict "$1"
    "$1/Contents/MacOS/WeChatEngine" verify --folder "$1/Contents/Resources/Example" >/dev/null
}
ditto --norsrc "$app" "$work/files/$bundle"
check_app "$work/files/$bundle"
/usr/bin/python3 -I -B runtime/zip_artifact.py "$work/files/$bundle" "$work/packages/$name.zip"
ditto -x -k "$work/packages/$name.zip" "$work/unpacked"
check_app "$work/unpacked/$bundle"
diff -qr "$work/files/$bundle" "$work/unpacked/$bundle" >/dev/null
echo "Verified ZIP and extracted application."

# A portable, app-free demo. Use only the signed, generated Example, never
# a path selected by the user. Keep its layout and existing checksums intact.
demo="WeChatExport-$version-demo"
example="$app/Contents/Resources/Example"
test ! -L "$example" && test -f "$example/01 打开全部聊天记录.html"
ditto --norsrc "$example" "$work/$demo"
/usr/bin/python3 -I -B runtime/zip_artifact.py "$work/$demo" "$work/packages/$demo.zip"
ditto -x -k "$work/packages/$demo.zip" "$work/unpacked"
"$app/Contents/MacOS/WeChatEngine" verify --folder "$work/unpacked/$demo" >/dev/null
diff -qr "$example" "$work/unpacked/$demo" >/dev/null
echo "Verified self-contained demo and extracted files."

xcrun --sdk macosx swiftc -swift-version 5 -target arm64-apple-macos14.0 \
    -module-cache-path "$CLANG_MODULE_CACHE_PATH" runtime/Installer.swift -o "$work/draw"
"$work/draw" "$work/files/.background/install.tiff"
hdiutil create -quiet -fs HFS+ -format UDRW -srcfolder "$work/files" -volname "$title" "$work/write.dmg"
hdiutil attach -quiet -nobrowse -mountpoint "$mountpoint" "$work/write.dmg"
active=1
ln -s /Applications "$mountpoint/应用程序"
/usr/bin/python3 -I -B runtime/layout.py "$mountpoint" "$cache/layout"
hdiutil detach -quiet "$mountpoint"
active=0
image="$work/packages/$name.dmg"
hdiutil convert -quiet "$work/write.dmg" -format UDZO -imagekey zlib-level=9 -o "$image"
hdiutil verify -quiet "$image"
hdiutil attach -quiet -readonly -nobrowse -mountpoint "$mountpoint" "$image"
active=1
test "$(readlink "$mountpoint/应用程序")" = /Applications
/usr/bin/python3 -I -B runtime/layout.py "$mountpoint" "$cache/layout" --check
check_app "$mountpoint/$bundle"
hdiutil detach -quiet "$mountpoint"
active=0
echo "Verified read-only DMG, layout, embedded signatures and sample."
(cd "$work/packages"; shasum -a 256 "$name.dmg" "$name.zip" "$demo.zip" > SHA256SUMS.txt)
mv -n "$work/packages" "$output"
echo "Created local packages in $name. Not submitted for notarization."
