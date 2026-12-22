#!/bin/sh
# Usage: sh build.sh /path/to/Skype-SILK-SDK [output-binary]
set -eu
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    printf '%s\n' 'Usage: sh build.sh SDK_ROOT [OUTPUT_BINARY]' >&2
    exit 2
fi
here=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
sdk=$(CDPATH= cd -- "$1" && pwd)
dest=${2:-"$here/WeChatSilk"}
src="$sdk/SKP_SILK_SRC"
if [ ! -d "$src" ]; then src="$sdk/src"; fi
api="$sdk/interface"
if [ ! -f "$api/SKP_Silk_SDK_API.h" ] || [ ! -f "$src/SKP_Silk_dec_API.c" ]; then
    printf '%s\n' 'Provide the Skype SILK SDK root containing interface/ and SKP_SILK_SRC/.' >&2
    exit 2
fi
# Only Skype SDK translation units, never the Python binding or a CLI wrapper.
set -- "$src"/SKP_*.c
clang -arch arm64 -mmacosx-version-min=11.0 -std=gnu11 -Os -DNDEBUG \
    -fno-strict-aliasing -fwrapv -fstack-protector-strong -fvisibility=hidden \
    -ffunction-sections -fdata-sections -Wl,-dead_strip \
    -I"$api" -I"$src" "$here/decode.c" "$@" -o "$dest"
