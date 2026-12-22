"""Select built-ins from CPython's own configure output, using only SDK libraries."""
from pathlib import Path

modules = set("""
    array _bisect _csv _heapq _json _pickle _queue _random _struct _zoneinfo
    math _decimal binascii _bz2 zlib _md5 _sha1 _sha2 _sha3 _blake2 _hmac
    pyexpat _elementtree _codecs_cn _codecs_hk _codecs_iso2022 _codecs_jp
    _codecs_kr _codecs_tw _multibytecodec unicodedata fcntl grp mmap
    _posixsubprocess resource select termios _ctypes _sqlite3
""".split())
rows = [line for line in Path("Modules/Setup.stdlib").read_text().splitlines()
        if line.split(" ", 1)[0] in modules]
missing = modules - {row.split(" ", 1)[0] for row in rows}
if missing:
    raise SystemExit(f"Missing CPython modules: {sorted(missing)}")
Path("Modules/Setup.local").write_text("*static*\n" + "\n".join(rows) + "\n")
