"""Offline regression tests for replies and old exports. Run python3 -I -B test_quotes.py."""
from contextlib import closing
import hashlib
import html
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


PROGRAM = Path(__file__).resolve().with_name("wechat_txt.py")
CONTACT = "fictional-botanical-garden"
SAMPLE = "SYNTHETIC_METADATA_ONLY"
PICTURE = ('<?xml version="1.0"?>\n<msg><img aeskey="' + SAMPLE +
           '" cdnthumburl="demo"><live><duration>0</duration></live></img></msg>')
NESTED = ('<msg><appmsg appid=""><title>东门集合</title><type>57</type>'
          '<appattach><aeskey>' + SAMPLE + '</aeskey></appattach></appmsg>'
          '<fromusername>demo-friend</fromusername></msg>')


def reply(payload, kind, mode="escaped", title="收到"):
    if mode == "escaped":
        payload = html.escape(payload)
    elif mode == "cdata":
        payload = "<![CDATA[" + payload + "]]>"
    elif mode != "inline":
        raise ValueError(mode)
    return ('<msg><appmsg><title>' + html.escape(title) + '</title><type>57</type>'
            '<refermsg><type>' + str(kind) + '</type><content>' + payload +
            '</content></refermsg></appmsg></msg>')


def snapshot(root):
    return {path.relative_to(root): hashlib.sha256(path.read_bytes()).digest()
            for path in root.rglob("*") if path.is_file()}


def read_chunk(directory):
    chunk, = (directory / "data").glob("*/0.js")
    record = chunk.read_text(encoding="utf-8").strip()
    if not record.startswith("window.WXChunk(") or not record.endswith(");"):
        raise ValueError("Unexpected data format")
    prefix, number, rows = record[:-2].split(",", 2)
    return chunk, prefix + "," + number + ",", json.loads(rows)


class ReplyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="reply-fixture-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, {"HOME": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.assertEqual(self.root, Path.home())
        spec = importlib.util.spec_from_file_location("demo_exporter", PROGRAM)
        self.wx = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.wx)
        self.addCleanup(self.wx.decoder.close)

    def render(self, payload, typ=49):
        _, text, err = self.wx.render(payload, typ, 1, None,
                                      {"kind": "person", "name": "模拟联系人"}, {})
        self.assertEqual(err, 0)
        return text

    def assert_no_metadata(self, text):
        for value in (SAMPLE, "aeskey", "cdnthumburl", "fromusername", "demo-friend",
                      "<msg", "<appmsg", "<refermsg", "<?xml", "&lt;msg"):
            self.assertNotIn(value, text)

    def test_media(self):
        for kind, tag, label in ((3, "img", "图片"), (43, "videomsg", "视频"),
                                 (34, "voicemsg", "语音"), (47, "emoji", "表情")):
            for mode in ("escaped", "cdata", "inline"):
                with self.subTest(kind=kind, mode=mode):
                    body = '<msg><' + tag + ' aeskey="' + SAMPLE + '"/></msg>'
                    text = self.render(reply(body, kind, mode))
                    self.assertEqual(text, "[引用] 收到\n引用内容：[" + label + "]")
                    self.assert_no_metadata(text)

    def test_image_xml_and_group_sender(self):
        for content in (PICTURE, "member_demo:\n" + PICTURE):
            with self.subTest(group=content.startswith("member")):
                text = self.render(reply(content, 3))
                self.assertIn("[图片]", text)
                self.assert_no_metadata(text)

    def test_quoted_reply_keeps_inner_title(self):
        for mode in ("escaped", "cdata", "inline"):
            with self.subTest(mode=mode):
                text = self.render(reply(NESTED, 49, mode, title="下周见\n带伞"))
                self.assertTrue(text.startswith("[引用] 下周见\n带伞\n引用内容："))
                self.assertIn("东门集合", text)
                self.assert_no_metadata(text)

    def test_multiple_reply_levels(self):
        inner = reply(PICTURE, 3, title="本周路线")
        text = self.render(reply(inner, 49, title="请收藏"))
        self.assertIn("请收藏", text)
        self.assertIn("本周路线", text)
        self.assertIn("[图片]", text)
        self.assert_no_metadata(text)

    def test_legacy_summary(self):
        quotes = self.wx.sibling("quote_text")
        contents = [(PICTURE, "[图片]"), ("member_demo:\n" + PICTURE, "[图片]"),
                    (html.escape(html.escape(NESTED)), "东门集合"),
                    ('<msg><videomsg aeskey="' + SAMPLE, "[视频]")]
        for payload, expected in contents:
            for label in ("引用", "分享"):
                with self.subTest(label=label, expected=expected):
                    before = "[" + label + "] 收到\n引用内容：" + payload
                    after = quotes.repair(before, "other")
                    self.assertIn("收到", after)
                    self.assertIn(expected, after)
                    self.assert_no_metadata(after)
                    self.assertEqual(quotes.repair(after, "other"), after)
                    self.assertEqual(quotes.repair(before, "text"), before)

    def test_quoted_link(self):
        link = ('<msg><appmsg><title>展览 &amp; 放映</title><type>5</type>'
                '<appattach><aeskey>' + SAMPLE + '</aeskey></appattach></appmsg></msg>')
        text = self.render(reply(link, 49))
        self.assertIn("展览 & 放映", text)
        self.assert_no_metadata(text)

    def test_literal_text(self):
        literal = "比较 x < 2 && y > 1\n保留 <code> 标记 🪴"
        self.assertEqual(self.render(literal, 1), literal)
        self.assertEqual(self.render(PICTURE, 1), PICTURE)
        self.assertEqual(self.render(reply(literal, 1)), "[引用] 收到\n引用内容：" + literal)

    def test_document_type_not_expanded(self):
        # A literal, internal entity is sufficient to detect unwanted expansion.
        body = ('<!DOCTYPE msg [<!ENTITY sample "EXPANDED_MARKER">]>'
                '<msg><appmsg><title>&sample;</title><type>57</type></appmsg></msg>')
        text = self.render(reply(body, 49))
        self.assertIn("收到", text)
        self.assertNotIn("EXPANDED_MARKER", text)
        self.assertNotIn("DOCTYPE", text)

    def cli(self, *args):
        p = subprocess.run([sys.executable, "-I", "-B", str(PROGRAM), *map(str, args)],
                           cwd=self.root, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=25)
        self.assertEqual(p.returncode, 0, (p.stdout, p.stderr))
        return json.loads(p.stdout)

    def export(self):
        source = self.root / "DB"
        source.mkdir()
        db_file = source / "message_2.sqlite"
        table = "Chat_" + hashlib.md5(CONTACT.encode()).hexdigest()
        with closing(sqlite3.connect(str(db_file))) as db, db:
            db.execute("CREATE TABLE Friend(userName TEXT,remark TEXT)")
            db.execute("INSERT INTO Friend VALUES(?,?)", (CONTACT, "模拟花园"))
            db.execute("CREATE TABLE " + table + " (Message BLOB,CreateTime INTEGER,"
                       "Des INTEGER,Type INTEGER,MesLocalID INTEGER)")
            items = [("普通消息 🪴", 1), (reply(PICTURE, 3), 49),
                     (reply(NESTED, 49, "cdata", "出发"), 49)]
            db.executemany("INSERT INTO " + table + " VALUES(?,?,?,?,?)",
                           [(s, 1710000000 + i, i % 2, t, i + 1)
                            for i, (s, t) in enumerate(items)])
        original = snapshot(source)
        diag = self.cli("diagnose", "--all", "--source", source)
        self.assertEqual((diag["total"], diag["skipped"]), (3, 0))
        exported = self.cli("export", "--all", "--source", source, "--output", self.root,
                            "--formats", "html,txt", "--layout", "classic")
        self.assertEqual((exported["messages"], exported["unreadable"]), (3, 0))
        self.assertEqual(original, snapshot(source))
        return Path(exported["output"])

    def assert_export(self, out):
        self.assertTrue((out / "index.html").is_file())
        txt, = out.glob("*.txt")
        _, _, rows = read_chunk(out)
        self.assertEqual(len(rows), 3)
        self.assertEqual([m["t"] for m in rows], [1710000000, 1710000001, 1710000002])
        self.assertEqual([m["me"] for m in rows], [True, False, True])
        self.assertEqual(rows[1]["text"], "[引用] 收到\n引用内容：[图片]")
        self.assertIn("东门集合", rows[2]["text"])
        text = txt.read_text(encoding="utf-8")
        for row in rows:
            self.assertIn(row["text"], text)
        self.assert_no_metadata(text)
        self.assert_no_metadata(json.dumps(rows, ensure_ascii=False))
        self.assert_no_metadata((out / "data/index.js").read_text(encoding="utf-8"))

    def test_export_and_diagnosis(self):
        self.assert_export(self.export())

    def legacy_export(self, collision=False):
        out = self.export()
        # Match the version 2 archive layout from before structured references.
        (out / "WeChatExport.json").unlink()
        index = out / "data/index.js"
        data = json.loads(index.read_text(encoding="utf-8").split("=", 1)[1].strip().rstrip(";"))
        data.pop("integrityVersion")
        data.pop("sourceSalt")
        for row in data["chats"]:
            row.pop("sourceDigest")
        data.pop("quotesVersion", None)
        index.write_text("window.WXIndex=" + self.wx.js_data(data) + ";\n", encoding="utf-8")
        media = out / "media" / data["chats"][0]["id"] / "001.bin"
        media.parent.mkdir(parents=True)
        media.write_bytes(b"synthetic media")
        chunk, prefix, rows = read_chunk(out)
        txt, = out.glob("*.txt")
        original = rows[1]["text"]
        legacy = "[引用] 收到\n引用内容：" + PICTURE
        rows[1]["text"] = legacy
        for row in rows:
            row.pop("quote", None)
        transcript = txt.read_text(encoding="utf-8").replace(original, legacy)
        if collision:
            transcript = transcript.replace(rows[0]["text"], legacy)
            rows[0]["text"] = legacy
        chunk.write_text(prefix + self.wx.js_data(rows) + ");\n", encoding="utf-8")
        txt.write_text(transcript, encoding="utf-8")
        return out, media

    def test_repair_in_separate_directory(self):
        out, media = self.legacy_export()
        before = snapshot(out)
        result = self.cli("repair", "--folder", out)
        self.assertEqual(result["fixed"], 1)
        self.assertEqual(len(result["outputs"]), 1)
        repaired = Path(result["outputs"][0])
        self.assertEqual(repaired.parent, out.parent)
        self.assertNotEqual(repaired, out)
        self.assertEqual(snapshot(out), before)
        self.assertEqual((repaired / media.relative_to(out)).read_bytes(), media.read_bytes())
        self.assert_export(repaired)
        self.assertEqual(self.cli("verify", "--folder", repaired)["mode"], "checksum")
        repeat = self.cli("repair", "--folder", repaired)
        self.assertEqual((repeat["outputs"], repeat["fixed"]), ([], 0))

    def test_repair_does_not_replace_an_identical_typed_message(self):
        out, _ = self.legacy_export(collision=True)
        before = snapshot(out)
        result = self.cli("repair", "--folder", out)
        repaired = Path(result["outputs"][0])
        txt = next(repaired.glob("*.txt")).read_text()
        _, _, rows = read_chunk(repaired)
        self.assertIn(PICTURE, rows[0]["text"])
        self.assertNotIn(PICTURE, rows[1]["text"])
        self.assertLess(txt.index(rows[0]["text"]), txt.index(rows[1]["text"]))
        self.assertEqual(snapshot(out), before)

    def test_repair_batch_isolates_errors_and_skips_finder_sidecars(self):
        out, _ = self.legacy_export()
        (out / "._copy.txt").write_bytes(b"\xff\x00")
        bad = self.root / "Incomplete"
        bad.mkdir()
        (bad / "未完成.partial").touch()
        result = self.cli("repair", "--folder", bad, "--folder", out)
        self.assertEqual((result["errors"], result["fixed"]), (1, 1))
        self.assertIn("第 1 份", result["message"])
        self.assertIn("未完成", result["message"])
        copy = Path(result["outputs"][0])
        self.assert_export(copy)
        self.assertEqual(self.cli("verify", "--folder", copy)["mode"], "checksum")

    def test_repair_refuses_to_write_inside_a_backup(self):
        out, _ = self.legacy_export()
        (out.parent / "Manifest.db").touch()
        before = snapshot(out.parent)
        with self.assertRaises(self.wx.Problem):
            self.wx.sibling("repair_archive").repair_one(out, vars(self.wx))
        self.assertEqual(snapshot(out.parent), before)

    def test_repair_preserves_positions_across_chunks(self):
        out, _ = self.legacy_export()
        first, prefix, rows = read_chunk(out)
        txt, = out.glob("*.txt")
        index = out / "data/index.js"
        doc = json.loads(index.read_text().split("=", 1)[1].strip()[:-1])
        doc["chats"][0].update(count=602, chunks=2)
        index.write_text("window.WXIndex=" + self.wx.js_data(doc) + ";\n")
        # Exactly one pasted literal between two generated references.
        pasted = dict(rows[0], text=rows[1]["text"])
        items = [rows[0]] * 599 + [rows[1], pasted, rows[1]]
        first.write_text(prefix + self.wx.js_data(items[:600]) + ");\n")
        (first.parent / "1.js").write_text(prefix[:-2] + "1," + self.wx.js_data(items[600:]) + ");\n")
        header = txt.read_text().split("\n\n", 1)[0]
        lines = [f'[2024-03-09 16:00:00] {m["who"]}  {m["text"]}\n' for m in items]
        txt.write_text(header + "\n\n" + "".join(lines))
        before = snapshot(out)
        result = self.cli("repair", "--folder", out)
        copy = Path(result["outputs"][0])
        self.assertEqual(result["fixed"], 2)
        self.assertEqual(self.cli("verify", "--folder", copy)["messages"], 602)
        self.assertEqual((copy / txt.name).read_text().count(PICTURE), 1)
        self.assertEqual(snapshot(out), before)

    def test_html_only_repair_and_ambiguous_transcript(self):
        out, _ = self.legacy_export()
        txt, = out.glob("*.txt")
        txt.write_text(txt.read_text().replace("普通消息 🪴", "普通消息 🪴\n[2024-03-09 16:00:00] 我  模拟行"))
        before = snapshot(out)
        with self.assertRaises(self.wx.integrity.CheckFailed):
            self.wx.sibling("repair_archive").repair_one(out, vars(self.wx))
        self.assertEqual(before, snapshot(out))
        # Pure HTML archives do not need a matching TXT to repair a reference.
        txt.unlink()
        result = self.cli("repair", "--folder", out)
        copy = Path(result["outputs"][0])
        self.assertEqual(result["fixed"], 1)
        self.assertFalse(self.cli("verify", "--folder", copy)["txt"])
        self.assertNotIn(PICTURE, read_chunk(copy)[2][1]["text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
