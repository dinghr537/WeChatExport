"""Offline synthetic tests: python3 -I -B src/test_local_images.py."""
import base64
import importlib.util
import io
from pathlib import Path
import stat
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

spec = importlib.util.spec_from_file_location('local_images', Path(__file__).with_name('local_images.py'))
images = importlib.util.module_from_spec(spec)
spec.loader.exec_module(images)


def png(w=1, h=1):
    def part(tag, data):
        return (struct.pack('>I', len(data)) + tag + data +
                struct.pack('>I', zlib.crc32(tag+data)))
    return (b'\x89PNG\r\n\x1a\n' + part(b'IHDR', struct.pack('>2I5B', w, h, 8, 0, 0, 0, 0)) +
            part(b'IDAT', zlib.compress(b'\0\xff')) + part(b'IEND', b''))


def jpeg():
    # A single grayscale 8x8 block with one-symbol DC and AC Huffman tables.
    def seg(marker, data):
        return bytes([255, marker]) + struct.pack('>H', len(data)+2) + data
    table = b'\x01' + bytes(16)
    return (b'\xff\xd8' + seg(0xdb, b'\0'+b'\1'*64) +
            seg(0xc0, bytes([8,0,8,0,8,1,1,17,0])) +
            seg(0xc4, b'\0'+table+b'\x10'+table) +
            seg(0xda, bytes([1,1,0,0,63,0])) + b'\x3f\xff\xd9')


def riff(parts):
    return b'RIFF' + struct.pack('<I', len(parts)+4) + b'WEBP' + parts


def part(tag, data):
    return tag + struct.pack('<I', len(data)) + data + bytes(len(data)%2)


PNG = png()
JPG = jpeg()
GIF = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==')
WEBP = base64.b64decode('UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA')
ANIMATED = riff(part(b'VP8X', b'\2'+bytes(9)) + part(b'ANIM', bytes(6)) +
                part(b'ANMF', bytes(16)+WEBP[12:]))


def package(entries, compression=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=compression) as archive:
        for key, value in entries:
            archive.writestr(key, value)
    return buf.getvalue()


class LocalImagesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'opaque'

    def get(self, raw):
        self.file.write_bytes(raw)
        return list(images.iter_payloads(self.file))

    def test_direct_and_magic(self):
        for ext, raw in [('gif', GIF), ('png', PNG), ('jpg', JPG), ('webp', WEBP), ('webp', ANIMATED)]:
            with self.subTest(ext=ext, length=len(raw)):
                self.assertEqual(images.detect_image(raw), ext)
                self.assertEqual(self.get(raw), [raw])
                for i in range(len(raw)):
                    self.assertEqual(images.detect_image(raw[:i]), '')
                self.assertEqual(images.detect_image(raw + b'bad'), '')

    def test_corrupt_and_oversize(self):
        for data in (b'', b'<img src="https://example.invalid/">', b'<svg/>', png(0), png(7000,7000),
                     PNG[:-5]+b'Z'+PNG[-4:], GIF[:6]+bytes(4)+GIF[10:],
                     JPG.replace(b'\0\x08\0\x08',bytes(4)), riff(part(b'VP8X', bytes(10))),
                     WEBP[:23]+bytes(3)+WEBP[26:], riff(part(b'VP8L', bytes(8)))):
            self.assertEqual(images.detect_image(data), '')
        with patch.object(images, 'MAX_IMAGE', len(PNG)-1):
            self.assertEqual(self.get(PNG), [])
            self.assertEqual(self.get(package([('test',PNG),('small',GIF)])), [GIF])

    def test_packages(self):
        for compression in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raw = package([('some-file',GIF), ('folder/文件',PNG), ('fake.gif',b'unrelated'),
                           ('inner.zip',package([('no',JPG)])), ('last',WEBP)], compression)
            self.assertEqual(self.get(raw), [GIF, PNG, WEBP])
            self.assertEqual(self.get(raw[:-5]), [])
            with patch.object(images,'MAX_ENTRIES',3):
                self.assertEqual(self.get(raw), [])
            with patch.object(images,'MAX_TOTAL',len(GIF)):
                self.assertEqual(self.get(raw), [GIF])
            with patch.object(images,'MAX_ARCHIVE',len(raw)-1):
                self.assertEqual(self.get(raw), [])
            with patch.object(images,'MAX_DIRECTORY',32):
                self.assertEqual(self.get(raw), [])

    def test_unsafe_members(self):
        link = zipfile.ZipInfo('link')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        names = [link, '../output', '/root', 'C:/root', 'a/../../file', 'a\\..\\file',
                 'dir/._hidden', '__MACOSX/file', 'dir/', 'dir/./bar']
        raw = package([(key, GIF) for key in names]+[('ok',JPG)])
        self.assertEqual(self.get(raw), [JPG])
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_bad_crc_and_symbolic_link(self):
        raw = package([('bad',PNG),('ok',GIF)], zipfile.ZIP_STORED)
        self.assertEqual(self.get(raw.replace(PNG,bytes(len(PNG)))), [GIF])
        link = self.file.with_suffix('.link')
        link.symlink_to(self.file)
        self.assertEqual(list(images.iter_payloads(link)), [])
        self.assertEqual(list(images.iter_payloads(self.file.parent)), [])
        self.assertEqual(list(images.iter_payloads(self.file.parent/'missing')), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
