"""Synthetic-only naming and archive tests. Run python3 -B src/test_archive_names.py."""
import json
import os
import tempfile
import unittest
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest import mock

import archive_names as names


class NamingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="wx-names-synthetic-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.when = datetime(2026, 12, 18, 2, 5, 38)
        self.stamp = " · 2026-12-18 02.05"
        self.expected = self.base / ("甲、乙" + self.stamp)

    def legacy(self, suffix="abc2_345"):
        old = self.base / ("WeChat-20261218-020538-" + suffix)
        old.mkdir()
        (old / "index.html").write_text("<!doctype html><title>模拟数据</title>", encoding="utf-8")
        self.rows = []
        for n, display in enumerate(("甲", "乙")):
            sid = "%012x.%032x" % (n + 1, n + 11)
            r = dict(id=sid, name=display, user=display, count=601 if not n else 1,
                     chunks=2 if not n else 1, account="测试", kind="person", aliases="",
                     latest=100-n, preview="模拟")
            self.rows.append(r)
            folder = old / "data" / sid
            folder.mkdir(parents=True)
            for i in range(r["chunks"]):
                count = min(600, r["count"] - 600 * i)
                messages = [{"t":99, "text":"模拟", "who":display, "me":False, "k":"text"}] * count
                payload = json.dumps(messages, ensure_ascii=False)
                (folder / f"{i}.js").write_text(f'window.WXChunk("{sid}",{i},{payload});\n',
                                               encoding="utf-8")
        self.index = old / "data" / "index.js"
        self.write_index()
        return old

    def write_index(self, version=2):
        data = dict(version=version, chats=self.rows, created="2026-12-18 02:06")
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        self.index.write_text("window.WXIndex=" + payload + ";\n", encoding="utf-8")

    def rejects(self, src):
        before = {p.name for p in self.base.iterdir()}
        with self.assertRaises((ValueError, OSError)):
            names.rename_legacy(src)
        self.assertEqual(before, {p.name for p in self.base.iterdir()})
        self.assertTrue(os.path.lexists(src))

    def test_exact_folders(self):
        for labels, expected in [
            (["甲"], "甲"),
            (["甲", "乙"], "甲、乙"),
            (list("甲乙丙丁戊"), "甲、乙 等 5 个会话"),
            (["甲", "甲", "甲"], "甲、甲 等 3 个会话"),
        ]:
            folder = names.make_folder(self.base, labels, self.when)
            self.assertTrue(folder.is_dir())
            self.assertEqual(folder.name, expected + self.stamp)

    def test_single_names_are_readable_and_portable(self):
        for label in ['CON','con.txt','Aux.资料','NUL','PRN.txt','COM1','LPT²','com¹.txt']:
            self.assertTrue(names.single_transcript(label,False).startswith('聊天 '))
            self.assertTrue(names.txt_name(label,set()).startswith('聊天 '))
        label='甲/乙:'+'🌙한e\u0301'*100
        one=names.make_folder(self.base,[label],self.when,single_kind='group')
        two=names.make_folder(self.base,[label],self.when,single_kind='group')
        self.assertNotEqual(one,two)
        self.assertIn('微信群聊',one.name)
        self.assertTrue(two.name.endswith('导出（2）'))
        for file in [one.name,two.name,names.single_transcript(label,True),
                     names.media_stem(0,1000000,'file',title=label)+'.pdf']:
            self.assertNotIn('/',file)
            self.assertNotIn(':',file)
            for form in ('NFC','NFD'):
                self.assertLessEqual(len(unicodedata.normalize(form,file).encode()),190)

    def test_timestamp_collisions_and_unsafe_attachment_titles(self):
        title='../a\\b?#%\u202e\x00'+'案例'*65
        files=[names.media_stem(0,seq,'file',title=title)+'.txt' for seq in (1,2)]
        self.assertNotEqual(*files)
        for file in files:
            self.assertTrue(file.startswith('时间未知'))
            self.assertFalse(any(c in file for c in '/\\?#%\u202e\x00'))
            self.assertIn('案例',file)

    def test_batch_folders_are_unique_and_safe_relative_urls(self):
        used=names.FilenameReservations()
        self.assertFalse(any(names.valid_child(s) for s in [
            "A/B · 单聊", "file:tmp · 群聊", "../ · 聊天", "群名#1 · 单聊", "a%2F · 单聊", ".", None]))
        labels=["林晓","林晓","lin","LIN","Café","Cafe\u0301","../%2F#\n?",'NUL.txt','🌟'*200,".DS_Store"]
        paths=[names.make_child(self.base,dict(name=label,kind="person"),used) for label in labels]
        self.assertEqual(paths[1].name,"林晓 · 单聊（2）")
        self.assertEqual(len({unicodedata.normalize("NFKC", f.name).casefold() for f in paths}),len(labels))
        for file in paths:
            self.assertEqual(file.parent,self.base)
            self.assertTrue(names.valid_child(file.name))
            self.assertLessEqual(len(unicodedata.normalize('NFD',file.name).encode()),136)
        rows=[dict(id=t*12+'.'+'1'*32,name='甲',kind='group',account='账户 1 · '+t*6)
              for t in ['a','b']]
        rows[1]['account']='模拟用户 #2 · bbbbbb'
        hints=names.account_hints(rows)
        self.assertEqual(set(hints.values()),{'账号 1','账号「模拟用户 ＃2」'})
        self.assertEqual(names.account_hints(rows[:1]),{})

    def test_new_folder_does_not_overwrite(self):
        self.expected.write_text("原文件", encoding="utf-8")
        path = names.make_folder(self.base, ["甲", "乙"], self.when)
        self.assertEqual(path.name, self.expected.name + "（2）")
        self.assertEqual(self.expected.read_text(encoding="utf-8"), "原文件")

    def test_competing_creators(self):
        with ThreadPoolExecutor(max_workers=5) as pool:
            paths = list(pool.map(lambda _: names.make_folder(self.base, ["甲"], self.when), range(12)))
        self.assertEqual(len(set(paths)), 12)
        self.assertTrue(all(p.is_dir() for p in paths))

    def test_safe_single_component_and_unknown(self):
        for item in ("../. /\\:\x00\r\n\t?\u202e\u2066<>| \ud800", ".", "    ", "..", "\x00"):
            folder = names.make_folder(self.base, [item], self.when)
            self.assertEqual(folder.parent, self.base)
            self.assertFalse(folder.name.startswith("."))
            self.assertNotRegex(folder.name, r'[/\\:?"<>|\x00-\x1f\u202e\u2066]')
            self.assertEqual(names.txt_name(item, set()), "会话.txt")
        self.assertEqual(names.txt_name("未匹配会话 a0b1c2d3e4", set()), "未匹配会话.txt")
        self.assertEqual(names.txt_name("未识别的聊天 a0b1c2d3e4", set()), "未识别的聊天.txt")

    def test_canonical_collision_and_case(self):
        used = set()
        self.assertEqual(names.txt_name("  Café  ", used), "Café.txt")
        self.assertEqual(names.txt_name("CAFE\u0301", used), "CAFÉ（2）.txt")
        self.assertEqual(names.txt_name("café.TXT", used), "café（3）.txt")
        self.assertEqual(names.txt_name("Straße", used), "Straße.txt")
        self.assertEqual(names.txt_name("STRASSE", used), "STRASSE（2）.txt")
        self.assertEqual(len(used), 5)

    def test_many_unmatched_chats_do_not_rescan_all_used_suffixes(self):
        used = names.FilenameReservations()
        self.assertEqual(names.txt_name("未识别的聊天（2）", used), "未识别的聊天（2）.txt")
        with mock.patch.object(names, "_fit", wraps=names._fit) as fit:
            outputs = [names.txt_name(f"未识别的聊天 {i:010x}", used) for i in range(1000)]
            self.assertLess(fit.call_count, 1100)
        self.assertEqual(len(used), 1001)
        self.assertEqual(outputs[0], "未识别的聊天.txt")
        self.assertEqual(outputs[1], "未识别的聊天（3）.txt")
        self.assertEqual(outputs[-1], "未识别的聊天（1001）.txt")

    def test_nfd_nfc_budgets_and_shared_long_prefix(self):
        used = set()
        prefix = "🐈한éê测试" * 120
        names_out = [names.txt_name(prefix + str(i), used) for i in range(15)]
        self.assertEqual(len(set(names_out)), 15)
        folder = names.make_folder(self.base, [prefix] * 5, self.when)
        self.assertTrue(folder.name.endswith(" 等 5 个会话" + self.stamp))
        self.assertIn("、", folder.name)
        for filename in names_out + [folder.name]:
            for form in ("NFC", "NFD"):
                self.assertLessEqual(len(unicodedata.normalize(form, filename).encode()), 190)

    def test_selected_only_and_macos_no_replace(self):
        first = self.legacy("abc2_341")
        second = self.legacy("abc2_342")
        source_node = second.stat().st_ino
        payload = self.index.read_bytes()
        self.expected.mkdir()  # Plain rename() would replace an empty directory.
        other_node = self.expected.stat().st_ino
        moved = names.rename_legacy(second)
        self.assertEqual(moved.name, self.expected.name + "（2）")
        self.assertEqual(self.expected.stat().st_ino, other_node)
        self.assertEqual(moved.stat().st_ino, source_node)
        self.assertEqual((moved / "data/index.js").read_bytes(), payload)
        self.assertFalse(second.exists())
        self.assertTrue(first.is_dir())
        self.rejects(moved)

    def test_collision_with_dangling_link(self):
        old = self.legacy()
        self.expected.symlink_to(self.base / "missing")
        moved = names.rename_legacy(old)
        self.assertTrue(self.expected.is_symlink())
        self.assertEqual(moved.name, self.expected.name + "（2）")

    def test_refuse_unrelated_name(self):
        old = self.legacy()
        for bad in ("Downloads", "WeChat-20261218-020538-", "WeChat-20261218-020538-abc2_345.extra",
                    "WeChat-20261318-020538-abc2_345", "WeChat-20261218-020538-abc2_345 copy"):
            invalid = old.rename(self.base / bad)
            self.rejects(invalid)
            invalid.rename(old)

    def test_partial_and_incomplete(self):
        old = self.legacy()
        for p in (old / "未完成.partial", old / "data" / ".导出.partial", old / ".pending.PARTIAL"):
            p.touch()
            self.rejects(old)
            p.unlink()
        last = old / "data" / self.rows[0]["id"] / "1.js"
        last.write_bytes(b"")
        self.rejects(old)
        last.unlink()
        self.rejects(old)
        last.write_bytes(b"ok")
        (old / "index.html").unlink()
        self.rejects(old)

    def test_refuse_symlinks(self):
        old = self.legacy()
        alias = self.base / "WeChat-20261218-020538-abc2_346"
        alias.symlink_to(old, target_is_directory=True)
        self.rejects(alias)
        parent = self.base / "alternate"
        parent.symlink_to(self.base, target_is_directory=True)
        self.rejects(parent / old.name)
        for path in (old / "index.html", self.index, old / "data" / self.rows[0]["id"], old / "data"):
            real = path.rename(self.base / "separate")
            path.symlink_to(real, target_is_directory=real.is_dir())
            self.rejects(old)
            path.unlink()
            real.rename(path)
        (old / "embedded-link").symlink_to(self.base / "missing")
        self.rejects(old)

    def test_rejects_executable_or_malformed_index(self):
        old = self.legacy()
        valid = self.index.read_text(encoding="utf-8")
        for payload in (valid + "doSomething();", "x=" + valid, "window.WXIndex=alert(1);",
                        valid.replace('{"version":2', '{"version":1,"version":2'),
                        valid.replace('"version":2', '"version":NaN'), "window.WXIndex={};",
                        valid.replace('"count":601', '"count":0'), valid.replace('"chunks":2','"chunks":1'),
                        valid.replace(self.rows[0]["id"], "../outside")):
            self.index.write_text(payload, encoding="utf-8")
            self.rejects(old)
        self.write_index(version=1)
        self.rejects(old)

    def test_no_unsafe_rename_fallback(self):
        old = self.legacy()
        with mock.patch.object(names.ctypes, "CDLL", return_value=object()):
            self.rejects(old)

    def test_reject_merged_conversations_and_extra_chunks(self):
        old = self.legacy()
        extra = old / "data" / ("e" * 12 + "." + "f" * 32)
        extra.mkdir()
        self.rejects(old)
        extra.rmdir()
        (old / "data" / self.rows[0]["id"] / "2.js").write_bytes(b"extra")
        self.rejects(old)


if __name__ == "__main__":
    unittest.main(verbosity=2)
