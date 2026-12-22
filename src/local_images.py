"""Read bounded, local JPEG/PNG/GIF/WebP data. No file extraction or network I/O."""
import os
from pathlib import Path
import re
import stat
import struct
import zipfile
import zlib

MAX_IMAGE = 16 * 1024**2
MAX_ARCHIVE = 128 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_ENTRIES = 1024
MAX_DIRECTORY = 1024**2
MAX_PARTS = 65536
_PNG = b'\x89PNG\r\n\x1a\n'
_NEXT_MARKER = re.compile(b'\xff[^\x00\xd0-\xd7\xff]')


def _dims(w, h):
    return 0 < w <= 16384 and 0 < h <= 16384 and w * h <= 40_000_000


def _jpeg(b):
    if not b.endswith(b'\xff\xd9'):
        return False
    pos, frame, scan = 2, False, False
    for _ in range(MAX_PARTS):
        if pos + 2 > len(b) or b[pos] != 255:
            return False
        marker = b[pos+1]
        if marker == 255:
            pos += 1
            continue
        pos += 2
        if marker == 0xd9:
            return frame and scan and pos == len(b)
        if marker in (0, 0xd8) or pos+2 > len(b):
            return False
        size = int.from_bytes(b[pos:pos+2], 'big')
        if size < 2 or pos+size > len(b):
            return False
        if marker in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
            if size < 11 or size != 8 + 3*b[pos+7]:
                return False
            h, w = struct.unpack_from('>HH', b, pos+3)
            if not _dims(w, h):
                return False
            frame = True
        if marker == 0xda:
            if not frame or size < 8 or size != 6 + 2*b[pos+2]:
                return False
            start = pos+size
            end = _NEXT_MARKER.search(b, start)
            if not end or end.start() == start:
                return False
            scan, pos = True, end.start()
        else:
            pos += size
    return False


def _png(b):
    pos, pixels = 8, 0
    for _ in range(MAX_PARTS):
        if pos + 12 > len(b):
            return False
        size, key = struct.unpack_from('>I4s', b, pos)
        end = pos + 8 + size
        if end + 4 > len(b) or zlib.crc32(memoryview(b)[pos+4:end]) != struct.unpack_from('>I', b, end)[0]:
            return False
        if pos == 8:
            if key != b'IHDR' or size != 13 or not _dims(*struct.unpack_from('>II', b, pos+8)):
                return False
        elif key == b'IHDR':
            return False
        elif key == b'IDAT':
            pixels += size
        elif key == b'IEND':
            return size == 0 and pixels > 0 and end + 4 == len(b)
        pos = end + 4
    return False


def _gif(b):
    if len(b) < 26 or b[-1] != 0x3b or not _dims(*struct.unpack_from('<HH', b, 6)):
        return False
    def table(flags):
        return (6 << (flags & 7)) if flags & 128 else 0
    pos, frames, budget = 13+table(b[10]), 0, MAX_PARTS
    while pos < len(b) and budget:
        kind = b[pos]
        pos += 1
        if kind == 0x3b:
            return frames > 0 and pos == len(b)
        if kind == 0x21:
            pos += 1
        elif kind == 0x2c:
            if pos+9 > len(b) or not _dims(*struct.unpack_from('<HH', b, pos+4)):
                return False
            pos += 9 + table(b[pos+8])
            if pos+2 > len(b) or not 2 <= b[pos] <= 8 or b[pos+1] == 0:
                return False
            pos += 1
            frames += 1
        else:
            return False
        while pos < len(b) and budget:
            budget -= 1
            n = b[pos]
            pos += n+1
            if n == 0:
                break
    return False


def _webp(b):
    if int.from_bytes(b[4:8], 'little') + 8 != len(b):
        return False
    def le24(p):
        return int.from_bytes(b[p:p+3], 'little')
    def chunks(pos, end, inner=False):
        valid, animated = False, False
        for _ in range(MAX_PARTS):
            if pos == end:
                return valid
            if pos + 8 > end:
                return False
            key, n = struct.unpack_from('<4sI', b, pos)
            p = pos+8
            pos = p + n + (n & 1)
            if pos > end:
                return False
            if key == b'VP8 ':
                if n <= 10 or b[p+3:p+6] != b'\x9d\x01\x2a':
                    return False
                w, h = struct.unpack_from('<HH', b, p+6)
                if not _dims(w & 0x3fff, h & 0x3fff):
                    return False
                valid = True
            elif key == b'VP8L':
                if n <= 5 or b[p] != 0x2f:
                    return False
                v = struct.unpack_from('<I', b, p+1)[0]
                if (v >> 29) or not _dims(1+(v & 0x3fff), 1+((v >> 14) & 0x3fff)):
                    return False
                valid = True
            elif key == b'VP8X':
                if inner or n != 10 or not _dims(1+le24(p+4), 1+le24(p+7)):
                    return False
                animated = bool(b[p] & 2)
            elif key == b'ANMF':
                if inner or not animated or n < 24 or not _dims(1+le24(p+6), 1+le24(p+9)):
                    return False
                if not chunks(p+16, p+n, True):
                    return False
                valid = True
        return False
    return chunks(12, len(b))


def detect_image(b: bytes) -> str:
    """Validate signatures, dimensions and structure, without decoding pixels."""
    if not isinstance(b, bytes) or not 12 <= len(b) <= MAX_IMAGE:
        return ''
    if b.startswith(b'\xff\xd8\xff') and _jpeg(b):
        return 'jpg'
    if b.startswith(_PNG) and _png(b):
        return 'png'
    if b.startswith((b'GIF87a', b'GIF89a')) and _gif(b):
        return 'gif'
    if b.startswith(b'RIFF') and b[8:12] == b'WEBP' and _webp(b):
        return 'webp'
    return ''


def _bounded_directory(f, size):
    # Reject split/ZIP64 packages and bound central directory work before ZipFile opens it.
    f.seek(max(0, size - 65557))
    tail = f.read(65557)
    p = tail.rfind(b'PK\x05\x06')
    if p < 0 or p+22 > len(tail):
        return False
    disk, first, here, count, length, offset, comment = struct.unpack_from('<4H2IH', tail, p+4)
    return (disk == first == 0 and here == count and 0 < count <= MAX_ENTRIES
            and 46*count <= length <= MAX_DIRECTORY and p+22+comment == len(tail)
            and offset+length+22+comment == size
            and not (p >= 20 and tail[p-20:p-16] == b'PK\x06\x07'))


def _allowed(info):
    name = info.orig_filename.replace('\\', '/')
    parts = name.split('/')
    return (not info.flag_bits & 1 and not info.is_dir()
            and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
            and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
            and 0 < info.file_size <= MAX_IMAGE and 0 < info.compress_size <= MAX_IMAGE + 65536
            and not any(part in ('', '.', '..', '__MACOSX') for part in parts)
            and not parts[-1].startswith('._') and ':' not in name and '\0' not in name)


def iter_payloads(path: Path):
    """Yield validated image bytes only, at most one archive level deep."""
    bad = (OSError, ValueError, OverflowError, RuntimeError, EOFError, zipfile.BadZipFile,
           zipfile.LargeZipFile, zlib.error, struct.error)
    try:
        with open(path, 'rb', opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or not 12 <= st.st_size <= MAX_ARCHIVE:
                return
            if f.read(4) != b'PK\x03\x04':
                if st.st_size <= MAX_IMAGE:
                    f.seek(0)
                    data = f.read(st.st_size+1)
                    if len(data) == st.st_size and detect_image(data):
                        yield data
                return
            if not _bounded_directory(f, st.st_size):
                return
            with zipfile.ZipFile(f) as archive:
                if len(archive.infolist()) > MAX_ENTRIES:
                    return
                remaining = MAX_TOTAL
                for info in archive.infolist():
                    if not _allowed(info) or info.file_size > remaining:
                        continue
                    remaining -= info.file_size
                    try:
                        with archive.open(info) as item:
                            data = item.read(info.file_size+1)
                        if len(data) == info.file_size and detect_image(data):
                            yield data
                    except bad:
                        continue
    except bad:
        return
