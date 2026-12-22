"""Synthetic offline integration tests. Run: python3 -I -B src/test_dictionary.py"""
import contextlib
import ctypes as C
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile
import zlib


class SyntheticZstd:
    """Produce actual Zstandard data in memory, without using any app data."""
    def __init__(self, lib):
        self.lib = lib
        p, n = C.c_void_p, C.c_size_t
        for name, ret, args in (
            ("ZDICT_trainFromBuffer", n, [p, n, p, C.POINTER(n), C.c_uint]),
            ("ZSTD_compressBound", n, [n]),
            ("ZSTD_createCCtx", p, []),
            ("ZSTD_freeCCtx", n, [p]),
            ("ZSTD_compress_usingDict", n, [p, p, n, p, n, p, n, C.c_int]),
        ):
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = ret, args

    def train(self):
        samples = [
            ("模拟会话的公开测试消息%d 第%d类，今天天气不错。" % (i, i % 10)).encode()
            + hashlib.shake_128(str(i).encode()).hexdigest(125).encode()
            for i in range(4000)
        ]
        dest = C.create_string_buffer(102400)
        lengths = (C.c_size_t * len(samples))(*map(len, samples))
        used = self.lib.ZDICT_trainFromBuffer(dest, len(dest), b"".join(samples), lengths, len(samples))
        if used != len(dest):
            raise AssertionError("训练字典长度异常 " + str(used))
        return dest.raw[:4] + (5).to_bytes(4, "little") + dest.raw[8:]

    def frame(self, body, dictionary=b""):
        data = body.encode() if isinstance(body, str) else body
        out = C.create_string_buffer(self.lib.ZSTD_compressBound(len(data)))
        ctx = self.lib.ZSTD_createCCtx()
        if not ctx:
            raise MemoryError("ZSTD_createCCtx")
        try:
            size = self.lib.ZSTD_compress_usingDict(
                ctx, out, len(out), data, len(data), dictionary or None, len(dictionary), 3
            )
            if self.lib.ZSTD_isError(size):
                raise AssertionError("模拟消息压缩失败")
            return out.raw[:size]
        finally:
            self.lib.ZSTD_freeCCtx(ctx)


def wrap_fixture(frame):
    """Create the test counterpart of the viewer's public resource format."""
    p, n, u = C.c_void_p, C.c_size_t, C.c_uint32
    crypt = C.CDLL("/usr/lib/libSystem.B.dylib").CCCrypt
    crypt.argtypes = [u, u, u, p, n, p, p, n, p, n, C.POINTER(n)]
    crypt.restype = C.c_int
    pad = 16 - len(frame) % 16
    src = frame + bytes([pad]) * pad
    out, used = C.create_string_buffer(len(src)), n()
    key = hashlib.md5(b"WCKey").hexdigest().encode("ascii")
    rc = crypt(0, 0, 0, key, len(key), bytes(16), src, len(src), out, len(out), C.byref(used))
    if rc or used.value != len(src):
        raise AssertionError("模拟资源生成失败")
    return out.raw, src


class MessageDictionaryTest(unittest.TestCase):
    fixture_dict = None

    def setUp(self):
        # Isolate HOME *before* module execution, including defaults captured
        # in Decoder.load/install. Never touch an existing user's cache.
        temp = tempfile.TemporaryDirectory(prefix="wx-zstd-fixtures-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"HOME":str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(Path.home(), self.root)
        src = Path(__file__).resolve().with_name("wechat_txt.py")
        spec = importlib.util.spec_from_file_location("wx_fixture", src)
        wx = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wx)
        self.wx, self.codec, self.dec = wx, wx.codec, wx.decoder
        self.addCleanup(self.dec.close)
        self.cache = self.codec.CACHE
        self.assertTrue(self.cache.is_relative_to(self.root))
        self.assertTrue(wx.DEFAULT.is_relative_to(self.root))
        self.assertFalse(self.cache.exists())
        lib = self.codec.zstdlib()
        self.assertIsNotNone(lib)
        self.z = SyntheticZstd(lib)
        if type(self).fixture_dict is None:
            type(self).fixture_dict = self.z.train()
        self.dictionary = type(self).fixture_dict
        self.assertEqual(self.dictionary[:8], self.codec.HEADER)
        self.assertEqual(len(self.dictionary), 102400)
        self.frame = self.z.frame(self.dictionary)
        self.resource, self.padded = wrap_fixture(self.frame)
        self.ipa = self.root / "模拟.ipa"
        self.member = self.codec.MEMBER

    @contextlib.contextmanager
    def fingerprints(self):
        # Only change these two constants on the private, in-memory test module.
        with patch.multiple(
            self.codec,
            DICT_MD5=hashlib.md5(self.dictionary).hexdigest(),
            RESOURCE_SHA1=hashlib.sha1(self.resource).hexdigest(),
        ):
            yield

    def command(self, *args):
        with patch.object(sys, "argv", ["wechat_txt.py", *map(str, args)]), \
                contextlib.redirect_stderr(io.StringIO()):
            return self.wx.run()

    def archive(self, members, method=zipfile.ZIP_DEFLATED):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(self.ipa, "w", compression=method) as z:
                for name, contents in members:
                    z.writestr(name, contents)
        return self.ipa

    def test_original_fingerprints_refuse_synthetic_dictionary(self):
        self.archive([(self.member, self.resource)])
        with self.assertRaises(self.codec.Invalid):
            self.dec.prepare(self.dictionary)
        with self.assertRaises(self.wx.Problem):
            self.command("dictionary", "--dictionary", self.ipa)
        self.assertFalse(self.cache.exists())
        self.assertFalse(self.dec.ready)

    def test_reject_bad_packages(self):
        link = zipfile.ZipInfo(self.member)
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases = [
            ("无字典", [("NotAMessageDictionary", b"abc")]),
            ("非标准路径", [("../" + self.member, self.resource)]),
            ("重复", [(self.member, self.resource)] * 2),
            ("空资源", [(self.member, b"")]),
            ("过大", [(self.member, bytes(self.codec.MAX_RESOURCE + 1))]),
            ("符号链接", [(link, b"unused")]),
        ]
        for label, members in cases:
            with self.subTest(label=label):
                pkg = self.archive(members)
                with self.assertRaises(self.codec.Invalid):
                    self.codec.extract_resource(pkg)
        self.archive([(self.member, b"abc")], zipfile.ZIP_BZIP2)
        with self.assertRaises(self.codec.Invalid):
            self.codec.extract_resource(self.ipa)
        self.archive([(self.member, self.resource)])
        self.ipa.write_bytes(self.ipa.read_bytes()[:-16])
        with self.assertRaises(self.codec.Invalid):
            self.codec.extract_resource(self.ipa)
        self.ipa.write_bytes(b"not a zip")
        with self.assertRaises(self.codec.Invalid):
            self.codec.extract_resource(self.ipa)
        with self.assertRaises(self.codec.Invalid):
            self.codec.unwrap(b"short")
        self.assertFalse(self.cache.exists())
        self.assertFalse((self.root / "Payload").exists())

    def test_bundled_dictionary_fallback_never_mutates_private_cache(self):
        folder=self.root/"component"
        folder.mkdir()
        built=folder/"5.zdict"
        built.write_bytes(self.dictionary)
        with self.fingerprints(), patch.multiple(self.codec,BUILTIN=built,
                BUILTIN_SHA256=hashlib.sha256(self.dictionary).hexdigest()):
            self.assertEqual(self.dec.load()['source'],'bundled')
            self.assertFalse(self.cache.exists())
            self.assertEqual(self.dec.unpack(self.z.frame("虚构消息",self.dictionary)),"虚构消息".encode())
            self.cache.parent.mkdir(parents=True)
            self.cache.write_bytes(b'invalid')
            self.assertEqual(self.dec.load()['source'],'bundled')
            self.assertEqual(self.cache.read_bytes(),b'invalid')
            self.cache.write_bytes(self.dictionary)
            self.assertEqual(self.dec.load()['source'],'imported')
            self.cache.unlink()
            built.unlink()
            built.symlink_to(self.ipa)
            self.assertFalse(self.dec.load()['ready'])
            built.unlink()
            built.write_bytes(bytes(102400))
            self.assertFalse(self.dec.load()['ready'])

    def test_cache_revalidation_and_damaged_resources(self):
        raw = self.root / "模拟.dict"
        raw.write_bytes(self.dictionary)
        with self.fingerprints():
            self.assertTrue(self.dec.install(raw, self.wx.guard)["ready"])
            self.assertEqual(self.cache.read_bytes(), self.dictionary)
            self.assertEqual(self.cache.stat().st_mode & 0o077, 0)
            corrupt = self.dictionary[:-1] + bytes([self.dictionary[-1] ^ 1])
            for data in (corrupt, self.dictionary[:-1], self.dictionary + b"x",
                         b"not a dictionary", self.resource[:-16]):
                raw.write_bytes(data)
                with self.assertRaises(self.codec.Invalid):
                    self.dec.install(raw, self.wx.guard)
                self.assertEqual(self.cache.read_bytes(), self.dictionary)
            for data in (corrupt, self.dictionary[:-1], self.dictionary + b"x", b""):
                self.cache.write_bytes(data)
                self.assertFalse(self.dec.load()["ready"])
                self.assertIsNone(self.dec.unpack(self.z.frame("模拟", self.dictionary)))
            raw.write_bytes(self.dictionary)
            self.assertTrue(self.dec.install(raw, self.wx.guard)["ready"])
            self.cache.unlink()
            self.cache.symlink_to(raw)
            self.assertFalse(self.dec.load()["ready"])
            with self.assertRaises(self.codec.Invalid):
                self.dec.install(raw, self.wx.guard)
            self.assertTrue(self.cache.is_symlink())
            self.assertEqual(raw.read_bytes(), self.dictionary)

    def test_decoder_limits_and_one_frame(self):
        payload = "模拟消息，独立字典和普通帧。" * 50
        encoded = payload.encode()
        frame = self.z.frame(payload, self.dictionary)
        plain = self.z.frame(payload)
        self.assertEqual(self.codec.frame_id(frame), 5)
        self.assertEqual(self.codec.frame_id(plain), 0)
        self.assertEqual(self.codec.frame_id("普通消息"), 0)
        self.assertEqual(self.dec.unpack(plain), encoded)
        self.assertIsNone(self.dec.unpack(frame))
        with self.fingerprints():
            self.dec.prepare(self.dictionary)
            for f in (frame, plain):
                self.assertEqual(self.dec.unpack(f, len(encoded)), encoded)
                self.assertIsNone(self.dec.unpack(f, len(encoded)-1))
                self.assertIsNone(self.dec.unpack(f[:-1]))
                self.assertIsNone(self.dec.unpack(f + f))
                self.assertIsNone(self.dec.unpack(f + b"\x00"))
            self.assertEqual(self.wx.decode_body(frame), (payload, "", False))
            self.assertEqual(self.wx.string(frame), payload)
            self.dec.close()
            self.dec.close()
            self.assertFalse(self.dec.ready)

    def test_full_archive_diagnosis_and_export(self):
        self.assertEqual(self.codec.unwrap(self.resource), self.padded)
        self.assertEqual(self.dec.unpack(self.frame), self.dictionary)
        self.archive([(self.member, self.resource), ("Payload/unused.txt", b"ignore")])
        self.assertEqual(self.codec.extract_resource(self.ipa), self.resource)
        other_dict = self.dictionary[:4] + (9).to_bytes(4, "little") + self.dictionary[8:]
        other = self.z.frame("模拟无关字典", other_dict)
        self.assertEqual(self.codec.frame_id(other), 9)
        frame5 = lambda body: self.z.frame(body, self.dictionary)
        bad = frame5("模拟损坏的截断消息，不能当成正确消息。")[:-3]
        self.assertEqual(self.codec.frame_id(bad), 5)
        content = [
            ("原生文字", 1),
            (frame5("合成字典文字一"), 1),
            (frame5("合成字典文字二 🌿"), 1),
            (frame5("<msg><title>模拟分享</title><type>5</type></msg>"), 49),
            (bad, 1),
            (frame5(b"\x80\xff"), 3),
            (other, 1),
            (self.z.frame("无字典 Zstd"), 1),
            (zlib.compress("模拟 zlib".encode()), 1),
            ("模拟 UTF16".encode("utf-16"), 1),
            (b"\x81\xfe", 1),
            (b"trailing zero\x00", 1),
        ]
        src = self.root / "synthetic"
        dst = self.root / "out"
        src.mkdir()
        dst.mkdir()
        table = "Chat_" + self.wx.checksum("synthetic_user")
        dbfile = src / "MM.sqlite"
        with contextlib.closing(sqlite3.connect(dbfile)) as db:
            db.execute("CREATE TABLE Friend(username TEXT, nickname TEXT)")
            db.execute("INSERT INTO Friend VALUES(?,?)", ("synthetic_user", "模拟会话"))
            db.execute(f"CREATE TABLE {table}(CreateTime INTEGER, MesLocalID INTEGER, Message BLOB, Type INTEGER, Des INTEGER)")
            db.executemany(f"INSERT INTO {table} VALUES(?,?,?,?,?)",
                           [(1700000000+i, i+1, value, kind, 1) for i, (value, kind) in enumerate(content)])
            db.commit()
        original = dbfile.read_bytes()
        diag = ("diagnose", "--source", src, "--all")
        def check(result, ready, skip, fixed, recovered, text_recovered):
            expected = dict(total=12, skipped=skip, fixed=fixed, previousSkipped=10,
                            dictReady=ready, candidates=5, recovered=recovered,
                            textCandidates=3, textRecovered=text_recovered)
            self.assertEqual({k:result[k] for k in expected}, expected)
            self.assertEqual(sum(result["counts"].values()), skip)
            self.assertNotIn("合成字典文字", json.dumps(result, ensure_ascii=False))
        with self.fingerprints():
            self.assertFalse(self.command("dictionary")["ready"])
            check(self.command(*diag), False, 7, 3, 0, 0)
            self.assertTrue(self.command("dictionary", "--dictionary", self.ipa)["ready"])
            self.assertEqual(self.cache.read_bytes(), self.dictionary)
            self.assertEqual(list(self.cache.parent.iterdir()), [self.cache])
            self.dec.close()
            self.assertTrue(self.command("dictionary")["ready"])
            after = self.command(*diag)
            check(after, True, 4, 6, 3, 2)
            self.assertEqual(after["counts"]["文字 · Zstd 解压失败"], 1)
            self.assertEqual(after["counts"]["文字 · 需要 Zstd 字典（编号 9）"], 1)
            result = self.command("export", "--source", src, "--all", "--output", dst,
                                  "--include", "text", "--formats", "html,txt")
            self.assertEqual((result["messages"], result["unreadable"]), (12, 4))
            archive = Path(result["output"])
            txt = (archive / "02 模拟会话 · 文字记录.txt").read_text(encoding="utf-8")
            page = next((archive / "归档资料（请保留）").glob("*/0.js")).read_text(encoding="utf-8")
            for text in ("合成字典文字一", "合成字典文字二 🌿", "模拟分享", "无字典 Zstd",
                         "模拟 zlib", "模拟 UTF16", "Zstd 解压失败", "需要 Zstd 字典（编号 9）"):
                self.assertIn(text, txt)
                self.assertIn(text, page)
            self.assertNotIn("模拟损坏的截断消息", txt)
            self.assertNotIn("模拟无关字典", page)
            self.assertEqual(dbfile.read_bytes(), original)
            self.cache.write_bytes(self.dictionary[:-1])
            check(self.command(*diag), False, 7, 3, 0, 0)
            self.assertFalse((self.root / "Payload").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
