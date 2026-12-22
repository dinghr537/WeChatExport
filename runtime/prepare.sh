#!/bin/bash
# Maintainer-only. Network requests are restricted to explicit --fetch.
# All inputs are checked before unpacking. No code or data comes from a backup.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
root="$PWD"
runtime="$root/runtime"
mode=local
if [[ $# == 1 && ( $1 == --fetch || $1 == --path ) ]]; then
    mode=$1
elif [[ $# != 0 ]]; then
    echo "Usage: bash runtime/prepare.sh [--fetch]" >&2
    exit 2
fi
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 || -L build ]]; then
    echo "Use an Apple silicon Mac in native mode with a real build directory." >&2
    exit 1
fi
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
if [[ -z "${DEVELOPER_DIR:-}" && -d /Applications/Xcode.app/Contents/Developer ]]; then
    export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer
fi
export SDKROOT
SDKROOT="$(xcrun --sdk macosx --show-sdk-path)"
export LC_ALL=C MACOSX_DEPLOYMENT_TARGET=14.0 CC=clang CXX=clang++ ARCHFLAGS="-arch arm64"
unset LDFLAGS CPPFLAGS PKG_CONFIG_PATH CPATH C_INCLUDE_PATH LIBRARY_PATH CFLAGS CXXFLAGS PYTHONHOME PYTHONPATH
cache="${WX_RUNTIME_CACHE:-$root/build/runtime-cache}"
if [[ "$cache" != /* || -L "$cache" || -L "$cache/sources" ]]; then
    echo "Choose an absolute, non-symlink WX_RUNTIME_CACHE directory." >&2
    exit 1
fi
mkdir -p "$cache/sources"
jobs="${JOBS:-6}"
[[ "$jobs" =~ ^[1-9][0-9]?$ ]] || exit 2
export JOBS="$jobs"
key=$(cd "$runtime" && shasum -a 256 sources.lock engine.c stdlib.py configure-python.py build-media.sh prepare.sh NOTICE.md | shasum -a 256 | cut -d' ' -f1)
ready="$cache/arm64-$key"
if [[ ! -e "$ready" && ! -L "$ready" ]]; then
    work=$(mktemp -d -t WeChatExportRuntime)
    staging=$(mktemp -d "$cache/.compile.XXXXXXXX")
    trap 'rm -rf -- "$work" "$staging"' EXIT
    export HOME="$work/home" TMPDIR="$work/tmp" CLANG_MODULE_CACHE_PATH="$work/modules"
    mkdir -p "$HOME" "$TMPDIR" "$CLANG_MODULE_CACHE_PATH"
    while read -r hash url || [[ -n "$hash" ]]; do
        name=${url##*/}
        source="$cache/sources/$name"
        if [[ -L "$source" ]]; then echo "Refusing linked source archive." >&2; exit 1; fi
        if [[ ! -f "$source" ]]; then
            if [[ "$mode" != --fetch ]]; then
                echo "Missing $name. Run bash runtime/prepare.sh --fetch once, or provide verified archives in the runtime cache." >&2
                exit 1
            fi
            echo "Downloading pinned $name for the build…" >&2
            curl -q --proto '=https' --proto-redir '=https' -fsSL --retry 2 --connect-timeout 20 --max-time 420 \
                -o "$staging/$name" "$url"
            (cd "$staging"; echo "$hash  $name" | shasum -a 256 -c - >&2)
            mv -n "$staging/$name" "$source"
        fi
        (cd "$cache/sources"; echo "$hash  $name" | shasum -a 256 -c - >&2)
        tar -xf "$source" -C "$work"
    done < "$runtime/sources.lock"

    out="$staging/kit"
    notes="$out/Resources/ThirdParty"
    mkdir -p "$out/MacOS" "$out/Frameworks" "$notes"/{Python,FFmpeg,Zstandard}
    cp -X "$runtime/NOTICE.md" "$runtime/sources.lock" "$notes/"
    echo "Compiling the isolated archive reader…" >&2
    (
        trap 'tail -28 "$work/python.log" | cut -c1-220 >&3' ERR
        cd "$work/Python-3.14.11"
        export LIBFFI_CFLAGS="-I$SDKROOT/usr/include/ffi -DUSING_APPLE_OS_LIBFFI=1" LIBFFI_LIBS="-lffi"
        export CFLAGS="-O2 -g0 -ffile-prefix-map=$PWD=."
        ./configure --prefix=/WeChatExportRuntime --without-ensurepip --without-remote-debug \
            --disable-shared --disable-test-modules --with-pkg-config=no --with-system-expat
        /usr/bin/python3 -I -B "$runtime/configure-python.py"
        # Force CPython's normal regeneration step. macOS make can treat
        # files updated within one second as having the same timestamp.
        sh Modules/makesetup -c Modules/config.c.in -s Modules Modules/Setup.local \
            Modules/Setup.stdlib Modules/Setup.bootstrap Modules/Setup
        mv config.c Modules/config.c
        grep -q 'PyInit__sqlite3' Modules/config.c
        # Statically selected hash modules already contribute their own objects.
        # Avoid passing those same objects to the linker a second time for HMAC.
        make -j "$jobs" BUILDEXE=.exe python.exe libpython3.14.a Modules/_hacl/libHacl_HMAC.a \
            'MODULE__HMAC_LDFLAGS=Modules/_hacl/Hacl_HMAC.o Modules/_hacl/Hacl_Streaming_HMAC.o'
        PYTHONTZPATH=/usr/share/zoneinfo ./python.exe -I -S -B "$runtime/stdlib.py" \
            "$PWD/Lib" "$out/Resources/stdlib.zip"
        clang -arch arm64 -mmacosx-version-min=14.0 -O2 -g0 -I. -IInclude \
            "$runtime/engine.c" libpython3.14.a Modules/_decimal/libmpdec/libmpdec.a \
            Modules/_hacl/libHacl_HMAC.a -framework CoreFoundation -lm -ldl -lz -lbz2 \
            -lexpat -lffi -lsqlite3 -Wl,-dead_strip -o "$out/MacOS/WeChatEngine"
        strip -x "$out/MacOS/WeChatEngine"
        cp -X LICENSE Doc/license.rst "$notes/Python/"
        sed -n '1,/^ \*\//p' Modules/_hacl/Hacl_HMAC.c > "$notes/Python/HACL-LICENSE"
    ) 3>&2 > "$work/python.log" 2>&1
    echo "Built the isolated archive reader." >&2
    (
        trap 'tail -16 "$work/zstd.log" >&3' ERR
        cd "$work/zstd-1.6.0/lib"
        make -j "$jobs" libzstd CC=clang ZSTD_LEGACY_SUPPORT=0 ZSTD_LIB_DEPRECATED=0 \
            LIBDIR=@rpath SONAME_FLAGS="-install_name @rpath/libzstd.dylib -compatibility_version 1 -current_version 1.6.0"
        cp -X libzstd.1.6.0.dylib "$out/Frameworks/libzstd.dylib"
        strip -x "$out/Frameworks/libzstd.dylib"
        cp -X ../LICENSE "$notes/Zstandard/"
    ) 3>&2 > "$work/zstd.log" 2>&1
    echo "Built the local Zstandard library." >&2
    (
        trap 'tail -20 "$work/media.log" >&3' ERR
        cd "$work/ffmpeg-9.1"
        bash "$runtime/build-media.sh"
        cp -X ffmpeg "$out/MacOS/WeChatMedia"
        cp -X COPYING.LGPLv2.1 LICENSE.md "$runtime/build-media.sh" \
            "$cache/sources/ffmpeg-9.1.tar.xz" "$notes/FFmpeg/"
    ) 3>&2 > "$work/media.log" 2>&1
    echo "Built the offline media converter." >&2
    (cd "$out" && find MacOS Frameworks Resources -type f | LC_ALL=C sort | while read -r file; do
        shasum -a 256 "$file"
    done > manifest.sha256)
    mv -n "$out" "$ready"
fi

# The cache is private build output. Check for truncated files, links and
# unexpected additions before the signing step, including during offline reuse.
[[ -d "$ready" && ! -L "$ready" && ! -L "$ready/manifest.sha256" ]] || exit 1
(
    cd "$ready" || exit 1
    test -z "$(find . ! -type d ! -type f -print -quit)" || exit 1
    test -x MacOS/WeChatEngine && test -x MacOS/WeChatMedia || exit 1
    test -s Frameworks/libzstd.dylib && test -s Resources/stdlib.zip || exit 1
    find MacOS Frameworks Resources -type f | LC_ALL=C sort | while read -r file; do
        shasum -a 256 "$file"
    done | cmp -s - manifest.sha256
) || { echo "Runtime cache changed. Move the affected arm64 cache directory aside and rebuild." >&2; exit 1; }
if [[ "$mode" == --path ]]; then
    printf '%s\n' "$ready"
else
    echo "Standalone components ready. Application builds can now run offline."
fi
