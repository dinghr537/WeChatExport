#!/bin/bash
# Build the unmodified upstream FFmpeg source as a separate, pipe-only tool.
# Run in the extracted ffmpeg-9.1 source directory with Apple's toolchain.
set -euo pipefail
export MACOSX_DEPLOYMENT_TARGET=14.0
./configure --prefix=/WeChatExportRuntime --arch=arm64 --target-os=darwin --cc=clang \
    --extra-cflags=-mmacosx-version-min=14.0 --extra-ldflags=-mmacosx-version-min=14.0 \
    --disable-autodetect --disable-network --disable-doc --disable-debug --enable-small \
    --disable-gpl --disable-nonfree --disable-version3 --disable-shared --enable-static \
    --disable-avdevice --disable-ffplay --disable-ffprobe --disable-everything \
    --enable-ffmpeg --enable-protocol=pipe --enable-demuxer=amr,ogg,hevc \
    --enable-parser=amr,flac,hevc,opus,vorbis \
    --enable-decoder=amrnb,amrwb,flac,hevc,opus,speex,vorbis \
    --enable-encoder=mjpeg,pcm_s16le --enable-muxer=image2pipe,pcm_s16le \
    --enable-filter=scale,aresample
make -j "${JOBS:-6}" ffmpeg
test "$(./ffmpeg -hide_banner -protocols | awk '/^  /{print $1}' | sort -u)" = pipe
grep -q '^#define CONFIG_NETWORK 0' config.h
grep -q '^#define CONFIG_GPL 0' config.h
grep -q '^#define CONFIG_NONFREE 0' config.h
grep -q '^#define CONFIG_VERSION3 0' config.h
