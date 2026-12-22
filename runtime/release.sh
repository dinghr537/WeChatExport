#!/bin/bash
# Make a local standalone build including the public dictionary. Never upload.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --fetch ) ]]; then
    echo "Usage: bash runtime/release.sh [--fetch]" >&2
    exit 2
fi
export WX_RELEASE_DIR="${WX_RELEASE_DIR:-$HOME/Downloads/WeChatExport-Local}"
export WX_PUBLIC_DICTIONARY_DIR="${WX_PUBLIC_DICTIONARY_DIR:-$HOME/Library/Caches/WeChatExport/PublicResources/v5}"
if [[ -e "$WX_RELEASE_DIR/WeChatExport.app" || -L "$WX_RELEASE_DIR/WeChatExport.app" ]]; then
    echo "Existing application retained. Choose an unused WX_RELEASE_DIR." >&2
    exit 1
fi
if [[ $# -eq 1 ]]; then
    bash runtime/prepare.sh --fetch
    /usr/bin/python3 -I -B runtime/dictionary.py "$WX_PUBLIC_DICTIONARY_DIR" --fetch
fi
bash build.sh --test
bash runtime/package.sh "$@"
