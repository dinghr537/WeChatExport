#!/bin/bash
# macOS, Apple silicon. All generated examples and tests live in a fresh directory.
set -euo pipefail
cd "$(dirname "$0")"
root="$PWD"
test_mode=no
if [[ $# == 1 && $1 == --test ]]; then
    test_mode=yes
elif [[ $# != 0 ]]; then
    echo 'Usage: bash build.sh [--test]' >&2
    exit 2
fi
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
    echo 'Use an Apple silicon Mac in a native arm64 terminal.' >&2
    exit 1
fi
if [[ -z "${DEVELOPER_DIR:-}" && -d /Applications/Xcode.app/Contents/Developer ]]; then
    export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
fi
export SDKROOT
SDKROOT="$(xcrun --sdk macosx --show-sdk-path)"
python=/usr/bin/python3
"$python" -I -B -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else "Python 3.9+ required")'
if ! command -v ffmpeg >/dev/null && [[ ! -x /opt/homebrew/bin/ffmpeg ]]; then
    echo 'FFmpeg is required to generate the synthetic example.' >&2
    exit 1
fi
if [[ -L build ]]; then echo 'Refusing to build through a symbolic link.' >&2; exit 1; fi
mkdir -p build
output="${WX_RELEASE_DIR:-$root/build}"
if [[ "$output" != /* || -L "$output" ]]; then
    echo 'The build output must be an absolute directory, not a link.' >&2
    exit 1
fi
if [[ -n "${WX_PUBLIC_DICTIONARY_DIR:-}" ]]; then
    # Keep the public resource, including the final package, outside the
    # repository. Never copy from Application Support or the user's cache.
    "$python" -I -B - "$output" <<'PY'
from pathlib import Path
import sys
if Path(sys.argv[1]).resolve().is_relative_to(Path.cwd().resolve()):
    raise SystemExit('Set WX_RELEASE_DIR outside the repository for the bundled edition.')
PY
fi
mkdir -p "$output"
out="$output/WeChatExport.app"
if [[ -e "$out" || -L "$out" ]]; then
    echo 'An earlier build exists. Move WeChatExport.app aside before rebuilding.' >&2
    exit 1
fi
# This is an offline lookup/build. Only runtime/prepare.sh --fetch may download.
kit="$(bash runtime/prepare.sh --path)"
stage=$(mktemp -d -t WeChatExportBuild)
trap 'rm -rf -- "$stage"' EXIT
app="$stage/WeChatExport.app"
bundle="$app/Contents"
rs="$bundle/Resources"
id=local.offline.WeChatExport.LocalMedia
export HOME="$stage/home"
export TMPDIR="$stage/tmp"
export CLANG_MODULE_CACHE_PATH="$stage/modules"
mkdir -p "$HOME" "$TMPDIR" "$bundle/MacOS" "$bundle/Frameworks" "$rs"
engine="$bundle/MacOS/WeChatEngine"
for helper in WeChatEngine WeChatMedia; do
    /bin/cp -X "$kit/MacOS/$helper" "$bundle/MacOS/$helper"
done
/bin/cp -X "$kit/Frameworks/libzstd.dylib" "$bundle/Frameworks/"
/bin/cp -X "$kit/Resources/stdlib.zip" "$rs/"
/usr/bin/ditto --norsrc "$kit/Resources/ThirdParty" "$rs/ThirdParty"
if [[ -n "${WX_PUBLIC_DICTIONARY_DIR:-}" ]]; then
    "$python" -I -B runtime/dictionary.py "$WX_PUBLIC_DICTIONARY_DIR" --install "$rs"
fi
find "$rs/ThirdParty" -type d -exec chmod 755 {} +
find "$rs/ThirdParty" -type f -exec chmod 644 {} +
chmod 644 "$rs/stdlib.zip"
chmod 755 "$engine" "$bundle/MacOS/WeChatMedia" "$bundle/Frameworks/libzstd.dylib"
app_files=(index.html Interface.json wechat_txt.py chat_browser.py message_dictionary.py archive_names.py archive_integrity.py archive_batch.py quote_text.py local_images.py local_assets.py)
for name in "${app_files[@]}"; do
    /bin/cp -X "src/$name" "$rs/"
done
/bin/cp -X LICENSE silk/LICENSE-SILK.txt "$rs/"
"$python" -I -B - "$bundle" "$id" <<'PY'
import plistlib, sys
from pathlib import Path
contents = Path(sys.argv[1])
product = contents.parent.stem
chinese_name = '微信聊天导出'
info = dict(CFBundleExecutable=product, CFBundleName=chinese_name,
            CFBundleDisplayName=chinese_name, CFBundleIdentifier=sys.argv[2],
            CFBundlePackageType='APPL', CFBundleInfoDictionaryVersion='6.0',
            CFBundleDevelopmentRegion='zh-Hans', CFBundleShortVersionString='1.0.0',
            CFBundleVersion='2', LSMinimumSystemVersion='14.0', NSHighResolutionCapable=True,
            CFBundleIconFile='WeChatExport.icns', NSPrincipalClass='NSApplication',
            NSDownloadsFolderUsageDescription='在你选定的位置保存离线网页、TXT 和勾选的媒体文件。')
(contents / 'Info.plist').write_bytes(plistlib.dumps(info))
for language, name in [('zh-Hans', chinese_name), ('zh-Hant', '微信聊天匯出'), ('en', product)]:
    localized = dict(CFBundleName=name, CFBundleDisplayName=name)
    if language == 'zh-Hant':
        localized['NSDownloadsFolderUsageDescription'] = '在你選擇的位置儲存離線網頁、TXT 和勾選的媒體檔案。'
    if language == 'en':
        localized['NSDownloadsFolderUsageDescription'] = 'Save offline web pages, text and selected media in the folder you choose.'
    folder = contents / 'Resources' / (language + '.lproj')
    folder.mkdir()
    (folder / 'InfoPlist.strings').write_bytes(plistlib.dumps(localized, fmt=plistlib.FMT_BINARY))
PY
swift=(xcrun --sdk macosx swiftc -swift-version 5 -target arm64-apple-macos14.0 -sdk "$SDKROOT" -module-cache-path "$stage/modules")
"${swift[@]}" src/icon.swift -o "$stage/draw-icon"
"$stage/draw-icon" "$stage/WeChatExport.iconset"
"$python" -I -B - "$stage/WeChatExport.iconset" "$rs/WeChatExport.icns" <<'PY'
from pathlib import Path
import struct, sys
def block(kind, content):
    return struct.pack('>4sI', kind, len(content) + 8) + content
chunks = []
for base, standard, retina in [(16,b'icp4',b'ic11'), (32,b'icp5',b'ic12'),
                                (128,b'ic07',b'ic13'), (256,b'ic08',b'ic14'), (512,b'ic09',b'ic10')]:
    for kind, suffix, edge in [(standard, '', base), (retina, '@2x', base*2)]:
        png = (Path(sys.argv[1])/f'icon_{base}x{base}{suffix}.png').read_bytes()
        if not png.startswith(b'\x89PNG\r\n\x1a\n') or struct.unpack('>II',png[16:24]) != (edge,edge):
            raise SystemExit('Bad icon size')
        chunks.append(block(kind, png))
Path(sys.argv[2]).write_bytes(block(b'icns',b''.join(chunks)))
PY
swift_sources=(src/WeChatExport.swift src/Localization.swift src/BackupViews.swift src/ChatSelection.swift src/ExportOptions.swift src/ExportView.swift src/Privacy.swift src/ArchiveBrowser.swift src/ChatPlayback.swift src/ChatBrowseView.swift src/PlaybackViews.swift)
"${swift[@]}" -O -parse-as-library "${swift_sources[@]}" -o "$bundle/MacOS/WeChatExport"
sh silk/build.sh silk/sdk "$bundle/MacOS/WeChatSilk"
codesign --force --sign - --timestamp=none --identifier "$id.Zstandard" "$bundle/Frameworks/libzstd.dylib"
for helper in WeChatSilk WeChatMedia WeChatEngine; do
    codesign --force --sign - --timestamp=none --identifier "$id.$helper" "$bundle/MacOS/$helper"
done
/bin/cp -X test_media.py "$stage/"
"$python" -I -B "$stage/test_media.py"
if [[ -n "${WX_PUBLIC_DICTIONARY_DIR:-}" ]]; then
    "$engine" dictionary | "$python" -I -B -c 'import json,sys; s=json.load(sys.stdin); assert s["ready"] and s["source"]=="bundled"'
fi
"$engine" export --source "$stage/MediaDemo" --all --formats html \
    --include text,image,video,audio,file --avatars --stickers --output "$stage" > "$stage/demo.json"
"$python" -I -B - "$stage" "$rs" <<'PY'
import json, sys
from pathlib import Path
stage, resources = map(Path, sys.argv[1:])
data = json.loads((stage / 'demo.json').read_text())
if (data['chats'], data['messages'], data['media'], data['missing']) != (4, 628, 9, 3):
    raise SystemExit('Unexpected synthetic export')
demo = Path(data['output'])
if (demo.parent.resolve() != stage.resolve() or not data.get('batchLayout')
        or not (demo/'汇总资料（请保留）/index.js').is_file() or not (demo/'01 打开全部聊天记录.html').is_file()
        or len(list(demo.glob('*/01 打开聊天记录.html'))) != 4):
    raise SystemExit('Missing synthetic example')
for path in demo.rglob('*'):
    path.chmod(0o755 if path.is_dir() else 0o644)
demo.chmod(0o755)
demo.rename(resources / 'Example')
PY
codesign --force --sign - --timestamp=none --identifier "$id" "$app"
codesign --verify --deep --strict "$app"
if [[ "$test_mode" == yes ]]; then
    "$python" -I -B src/test_localization.py
    mkdir -p "$stage/src" "$stage/silk"
    for name in "${app_files[@]}"; do /bin/cp -X "$rs/$name" "$stage/src/"; done
    # The source-only compatibility tools are tested outside of the app.
    /bin/cp -X src/repair_archive.py src/enhance_archive.py "$stage/src/"
    /bin/cp -X src/verification.py src/test_*.py src/test_*.cjs "$stage/src/"
    /bin/cp -X validate_export.py extra_test.py "$stage/"
    /bin/cp -X "$bundle/MacOS/WeChatSilk" "$stage/src/WeChatSilk"
    "${swift[@]}" -parse-as-library -DWORKFLOW_TESTS "${swift_sources[@]}" src/test_workflow.swift -o "$stage/src/test-workflow"
    xcrun --sdk macosx clang -arch arm64 -mmacosx-version-min=14.0 -std=gnu11 -Os -DNDEBUG \
        -fno-strict-aliasing -fwrapv -Isilk/sdk/interface -Isilk/sdk/SKP_SILK_SRC \
        silk/tone.c silk/sdk/SKP_SILK_SRC/SKP_*.c -o "$stage/tone"
    for count in 1 2 5; do
        "$stage/tone" "$count" > "$stage/silk/tone-$count.silk"
    done
    (
        cd "$stage"
        "$engine" verify --folder "$rs/Example" > /dev/null
        "$python" -I -B src/test_standalone.py "$app"
        "$python" -I -B test_media.py --test
        "$python" -I -B src/verification.py "$rs/wechat_txt.py"
        "$python" -I -B validate_export.py "$rs/wechat_txt.py"
        "$python" -I -B extra_test.py "$rs/wechat_txt.py"
        "$python" -I -B src/test_export_safety.py "$rs/wechat_txt.py"
        "$python" -I -B src/test_integrity.py
        "$python" -I -B src/test_source.py
        "$python" -I -B src/test_browser.py
        "$python" -I -B src/test_single_archive.py
        WX_TEST_APP="$app" src/test-workflow
        "$python" -I -B src/test_dictionary.py
        "$python" -B src/test_archive_names.py
        "$python" -B src/test_quotes.py
        "$python" -I -B src/test_local_images.py
        "$python" -I -B src/test_enhance.py
        node src/test_jump.cjs
        if [[ -f src/test_visual.cjs ]]; then node src/test_visual.cjs; fi
    )
fi
/bin/mv -n "$app" "$output/"
if [[ -e "$app" ]]; then echo 'Destination already exists.' >&2; exit 1; fi
# Finder may set its bundle flag when copying into a synced folder.
if [[ "$(/usr/bin/xattr -px com.apple.FinderInfo "$out" 2>/dev/null | tr -d ' \n' || true)" == "0000000000000000200000000000000000000000000000000000000000000000" ]]; then
    /usr/bin/xattr -d com.apple.FinderInfo "$out"
fi
codesign --verify --deep --strict "$out"
echo "$out"
