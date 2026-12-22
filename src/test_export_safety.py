"""Exercise normal, cancelled and low-space exports using only invented conversations."""
import base64
from contextlib import closing, contextmanager, redirect_stderr
import datetime
import errno
from hashlib import md5, sha256
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile


PROGRAM = Path(__file__).resolve().with_name("wechat_txt.py")
RESERVE = 10 * 1024**3 + 128 * 1024**2


def snapshot(folder):
    return {p.relative_to(folder): sha256(p.read_bytes()).digest()
            for p in folder.rglob("*") if p.is_file()}


class ExportSafetyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        environment = patch.dict(os.environ, {"HOME": str(self.home), "TMPDIR": str(self.home)})
        environment.start()
        self.addCleanup(environment.stop)
        self.assertEqual(Path.home(), self.home)
        self.wx = runpy.run_path(str(PROGRAM))
        self.source = self.home / "DB"
        self.output = self.home / "ExportDestination"
        self.source.mkdir()
        self.output.mkdir()
        self.arguments = [str(PROGRAM), "export", "--all", "--formats", "html,txt",
                          "--source", str(self.source), "--output", str(self.output)]
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.execute("CREATE TABLE Friend(userName TEXT, remark TEXT)")
            for i in (1, 2):
                user = f"synthetic_peer_{i}"
                db.execute("INSERT INTO Friend VALUES (?,?)", (user, f"PrivateLabel{i}"))
                table = "Chat_" + md5(user.encode()).hexdigest()
                db.execute(f"CREATE TABLE {table}(Message TEXT, CreateTime INTEGER, Des INTEGER, Type INTEGER)")
                db.execute(f"INSERT INTO {table} VALUES(?,?,1,1)", (f"PrivateBody{i}", 1700000000 + i))
        self.before = snapshot(self.source)
        self.gui = [str(PROGRAM), "export", "--cancel-on-eof", *self.arguments[3:]]
        account = sha256(b"local").hexdigest()[:12]
        self.selection = json.dumps([account + "." + md5(f"synthetic_peer_{i}".encode()).hexdigest()
                                     for i in (1, 2)]) + "\n"

    def assert_progress_private(self, progress):
        for marker in ("PrivateLabel", "PrivateBody", "synthetic_peer_", str(self.home)):
            self.assertNotIn(marker, progress)

    @contextmanager
    def gui_input(self):
        read, write = os.pipe()
        progress = StringIO()
        with os.fdopen(read) as stream, os.fdopen(write, "w") as sender:
            sender.write(self.selection)
            sender.flush()
            with patch.object(sys, "argv", self.gui), patch.object(sys, "stdin", stream), \
                    redirect_stderr(progress):
                yield sender
        self.assert_progress_private(progress.getvalue())
        self.assertEqual(self.before, snapshot(self.source))

    def test_reserve_accounts_for_next_write(self):
        with patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=RESERVE+4096)):
            self.wx["guard"](self.output, 4096)
            with self.assertRaises(self.wx["Problem"]):
                self.wx["guard"](self.output, 4097)

    def test_transcript_local_clock_matches_macos_across_dst_and_range(self):
        # Include both sides of daylight-saving gaps and repeated local hours.
        stamps = [1, 946684799, 1615715999, 1615716000, 1636275599, 1636275600,
                  1700000000.25, 2147483648, 32503679999]
        def compare():
            for stamp in stamps:
                expected = datetime.datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H:%M:%S")
                self.assertEqual(self.wx["short_time"](stamp), expected)
            for invalid in (0, 10**30):
                self.assertEqual(self.wx["short_time"](invalid), "时间未知")
        compare()
        try:
            for zone in ("America/Los_Angeles", "Asia/Shanghai", "UTC0"):
                with patch.dict(os.environ, TZ=zone):
                    time.tzset()
                    compare()
        finally:
            time.tzset()

    def test_txt_reserves_the_bytes_before_publishing(self):
        # Enough space for the marker, not even one complete transcript.
        with patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=RESERVE+64)), \
                patch.object(sys, "argv", self.arguments + ["--formats", "txt"]), \
                redirect_stderr(StringIO()), self.assertRaises(self.wx["LowSpace"]):
            self.wx["run"]()
        partial, = self.output.iterdir()
        self.assertTrue((partial / "未完成.partial").is_file())
        self.assertFalse(list(partial.rglob("*.txt")))
        self.assertEqual(self.before, snapshot(self.source))

    def test_media_copy_never_replaces_existing_file_or_link(self):
        src = self.home / "media"
        src.write_bytes(b"synthetic")
        old = self.output / "old.bin"
        old.write_bytes(b"previous")
        link = self.output / "linked.bin"
        link.symlink_to(old)
        for path in (old, link):
            with self.subTest(name=path.name), self.assertRaises(FileExistsError):
                self.wx["save_copy"](src, path)
        self.assertEqual(old.read_bytes(), b"previous")
        self.assertTrue(link.is_symlink())

    def test_copy_refuses_symlink_source_and_parent(self):
        src = self.home / "media"
        src.write_bytes(b"synthetic")
        link = self.home / "link"
        link.symlink_to(src)
        folder = self.home / "folder"
        folder.symlink_to(self.output)
        for origin, dest in ((link, self.output / "a"), (src, folder / "b")):
            with self.subTest(name=dest.name), self.assertRaises((OSError, self.wx["Problem"])):
                self.wx["save_copy"](origin, dest)
        self.assertFalse(list(self.output.iterdir()))

    def test_copy_does_not_publish_a_changed_source(self):
        src = self.home / "media"
        src.write_bytes(b"synthetic")
        dest = self.output / "media"

        def truncate_during_copy(_):
            if dest.with_name("media.partial").exists():
                src.write_bytes(b"")
            return SimpleNamespace(free=RESERVE+4096)

        with patch.object(shutil, "disk_usage", side_effect=truncate_during_copy), \
                self.assertRaises(self.wx["Problem"]):
            self.wx["save_copy"](src, dest)
        self.assertFalse(dest.exists())

    def test_preview_never_replaces_existing_file(self):
        src = self.home / "voice"
        src.write_bytes(b"#!SILK_V3")
        preview = self.output / "sample.wav"
        preview.write_bytes(b"previous")
        with patch.dict(self.wx["run"].__globals__, _preview_run=lambda *args: b"\x01\x02"), \
                self.assertRaises(FileExistsError):
            self.wx["decode_preview"](src, src.read_bytes(), "audio", self.output / "sample")
        self.assertEqual(preview.read_bytes(), b"previous")

    def test_filtered_export_reports_missing_stickers_and_unreadable_media(self):
        table = "Chat_" + md5(b"synthetic_peer_2").hexdigest()
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.executemany(f"INSERT INTO {table} VALUES(?,?,1,?)", [
                ("<msg><emoji/></msg>", 1700000010, 47), (b"\xffbad", 1700000011, 3)])
        before = snapshot(self.source)
        progress = StringIO()
        with patch.object(sys, "argv", self.arguments + ["--include", "image,image", "--stickers"]), \
                redirect_stderr(progress):
            result = self.wx["run"]()
        self.assert_progress_private(progress.getvalue())
        self.assertEqual(before, snapshot(self.source))
        self.assertEqual((result["requestedChats"], result["chats"], result["messages"]), (2, 1, 2))
        self.assertEqual((result["media"], result["missing"], result["posterOnly"]), (0, 1, 0))
        self.assertEqual((result["matchedStickers"], result["stickerMissing"]), (0, 1))
        root = Path(result["output"])
        index = json.loads((root / "汇总资料（请保留）/index.js").read_text().split("=", 1)[1].strip()[:-1])
        self.assertEqual(index["mediaFilter"], ["image", "sticker"])
        self.assertEqual((index["unreadable"], index["missing"]), (1, 1))
        self.assertEqual(index["sourceIssues"], result["sourceIssues"])
        file, = root.glob("*/归档资料（请保留）/*/0.js")
        rows = json.loads(file.read_text().split(",", 2)[2].strip()[:-2])
        self.assertNotIn("issue", rows[0])
        self.assertIn("二进制", rows[1]["issue"])
        transcript, = root.glob("*/*.txt")
        content = transcript.read_text()
        self.assertIn(rows[0]["missing"], content)
        self.assertNotIn("PrivateBody", content)

    def test_wrong_kind_converter_never_reports_an_audio_file_as_a_photo(self):
        source = self.home / "photo"
        source.write_bytes(b"#!SILK_V3")
        item = {"k": "image"}
        with patch.dict(self.wx["run"].__globals__, _preview_run=lambda *a: b"\x01\x02"):
            self.wx["save_media"](self.home, self.output, self.output / "media/chat/001",
                                  {"pic": source}, item, "")
        self.assertNotIn("src", item)
        self.assertFalse(item["playable"])
        self.assertEqual((self.output / item["raw"]).read_bytes(), source.read_bytes())
        self.assertFalse(list(self.output.rglob("*.wav")))

    def test_file_and_non_file_with_same_local_id(self):
        # Multiple message shards reuse local IDs. A link is not a competing attachment.
        table = "Chat_" + md5(b"synthetic_peer_2").hexdigest()
        message = "<msg><appmsg><title>example.txt</title><type>6</type></appmsg></msg>"
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.execute(f"ALTER TABLE {table} ADD COLUMN MesLocalID INTEGER")
            db.execute(f"INSERT INTO {table} VALUES(?,1700000100,1,49,123)", (message,))
        with closing(sqlite3.connect(self.source / "message_2.sqlite")) as db, db:
            db.execute(f"CREATE TABLE {table}(Message TEXT,CreateTime INTEGER,Des INTEGER,Type INTEGER,MesLocalID INTEGER)")
            db.execute(f"INSERT INTO {table} VALUES(?,1700000101,1,49,123)",
                       ("<msg><appmsg><title>link</title><type>5</type></appmsg></msg>",))
        root = self.home / "input"
        root.mkdir()
        self.source.rename(root / "DB")
        folder = root / "OpenData" / table[5:]
        folder.mkdir(parents=True)
        (folder / "123.txt").write_bytes(b"synthetic")
        args = self.arguments + ["--source", str(root), "--include", "file"]
        with patch.object(sys, "argv", args), redirect_stderr(StringIO()):
            one = self.wx["run"]()
            self.assertEqual((one["messages"], one["media"], one["missing"]), (1, 1, 0))
            with closing(sqlite3.connect(root / "DB/message_2.sqlite")) as db, db:
                db.execute(f"UPDATE {table} SET Message=?", (message,))
            ambiguous = self.wx["run"]()
        self.assertEqual((ambiguous["messages"], ambiguous["media"], ambiguous["missing"]), (2, 0, 2))
        self.assertFalse((Path(ambiguous["output"]) / "media").exists())

    def test_avatars_require_unambiguous_account_and_complete_identifier(self):
        root = self.home / "device"
        root.mkdir()
        pic = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
        domain = self.wx["WXDOMAIN"][0]
        owner, key = "a" * 32, "d" * 32
        tag = "e" * 12
        paths = [
            "Documents/other/HeadImg/" + key + ".pic",
            "Documents/" + owner + "/HeadImg/" + key + "d.pic",
        ]
        with closing(sqlite3.connect(root / "Manifest.db")) as db, db:
            db.execute("CREATE TABLE Files(fileID TEXT, relativePath TEXT, domain TEXT)")
            for i, name in enumerate(paths):
                ident = f"{i:040x}"
                (root / ident).write_bytes(pic)
                db.execute("INSERT INTO Files VALUES(?,?,?)", (ident, name, domain))
        with redirect_stderr(StringIO()):
            assets = self.wx["sibling"]("local_assets").LocalAssets(
                self.wx, root, False, [root / "Manifest.db", True], root,
                {tag: domain + "/Documents/" + owner}, {tag}, True, False)
        self.assertFalse(assets.portrait(self.output, tag, key))
        self.assertFalse((self.output / "media").exists())

    def test_oversized_web_payload_is_not_sealed(self):
        for module, attr in (("naming", "_INDEX_LIMIT"), ("integrity", "MAX_CHUNK")):
            with self.subTest(attr=attr), patch.object(self.wx[module], attr, 16), \
                    patch.object(sys, "argv", self.arguments), redirect_stderr(StringIO()), \
                    self.assertRaises(self.wx["Problem"]):
                self.wx["run"]()
        self.assertEqual(len(list(self.output.glob("*/未完成.partial"))), 2)
        self.assertFalse(list(self.output.glob("*/汇总资料（请保留）/WeChatExport.json")))

    def test_no_matching_media_does_not_create_a_partial_archive(self):
        for include in ("audio", "video,file"):
            with self.subTest(include=include), self.gui_input(), \
                    patch.object(sys, "argv", self.gui + ["--include", include]):
                with self.assertRaises(self.wx["Problem"]):
                    self.wx["run"]()
                self.assertIsNone(self.wx["control"].output)
                self.assertFalse(list(self.output.iterdir()))

    def test_filtered_scan_skips_text_then_reports_the_original_selection_size(self):
        table = "Chat_" + md5(b"synthetic_peer_2").hexdigest()
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.execute(f"INSERT INTO {table} VALUES(?,1700000003,1,3)", ("<msg><img/></msg>",))
        decode = self.wx["decode_body"]
        decoded = []

        def tracked(value):
            decoded.append(value)
            return decode(value)

        with patch.object(sys, "argv", self.arguments + ["--include", "image", "--avatars"]), \
                patch.dict(self.wx["run"].__globals__, decode_body=tracked), redirect_stderr(StringIO()):
            result = self.wx["run"]()
        self.assertEqual(decoded, ["<msg><img/></msg>"])
        self.assertEqual((result["requestedChats"], result["chats"], result["messages"]), (2, 1, 1))
        self.assertEqual((result["avatarMissing"], result["dictionaryNeeded"]), (1, 0))
        self.assertNotIn("PrivateLabel1", Path(result["output"]).name)

    def test_empty_template_cannot_be_reported_as_a_working_web_archive(self):
        (self.home / "index.html").touch()
        with patch.object(sys, "argv", self.arguments), redirect_stderr(StringIO()), \
                patch.dict(self.wx["run"].__globals__, RESOURCE=self.home), \
                self.assertRaises(self.wx["Problem"]):
            self.wx["run"]()
        self.assertFalse(list(self.output.iterdir()))

    def test_staging_quota_failure_is_not_a_skippable_missing_database(self):
        main = self.source / "message_1.sqlite"
        wal = self.source / "message_1.sqlite-wal"
        wal.write_bytes(b"synthetic wal")
        with patch.object(tempfile, "mkdtemp", side_effect=OSError(errno.ENOSPC, "full")), \
                self.assertRaises(self.wx["LowSpace"]):
            self.wx["stage"](main, wal, self.home)
        with patch.object(shutil, "disk_usage", return_value=SimpleNamespace(free=RESERVE)), \
                self.assertRaisesRegex(self.wx["LowSpace"], "临时"):
            self.wx["stage"](main, wal, self.home)

    def test_staging_detects_main_file_change_while_copying_wal(self):
        main = self.source / "message_1.sqlite"
        wal = self.source / "message_1.sqlite-wal"
        wal.write_bytes(b"synthetic wal")
        copy_bytes = self.wx["copy_bytes"]

        def copy_then_change(source, dest, *extra):
            copy_bytes(source, dest, *extra)
            if source == wal:
                with main.open("ab") as stream:
                    stream.write(b"changed")

        with patch.dict(self.wx["run"].__globals__, copy_bytes=copy_then_change), \
                self.assertRaises(self.wx["Problem"]):
            self.wx["stage"](main, wal, self.home)

    def test_gui_stop_inside_media_copy_leaves_only_marked_partial_output(self):
        digest = md5(b"synthetic_peer_2").hexdigest()
        root = self.home / "Input"
        root.mkdir()
        self.source = self.source.rename(root / "DB")
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.execute(f"ALTER TABLE Chat_{digest} ADD COLUMN MesLocalID INTEGER")
            db.execute(f"INSERT INTO Chat_{digest} VALUES('photo',1700000003,1,3,2)")
        self.before = snapshot(self.source)
        photo = root / "Img" / digest / "2.pic"
        photo.parent.mkdir(parents=True)
        with photo.open("xb") as image:
            image.write(b"\xff\xd8\xff")
            image.truncate(8 * 1024**2)
        self.gui += ["--source", str(root), "--include", "image"]
        with self.gui_input() as sender:
            def stop_copy(line):
                self.wx["log"](line)
                if line.startswith("正在复制媒体"):
                    sender.close()

            with patch.dict(self.wx["run"].__globals__, log=stop_copy), \
                    patch.object(self.wx["control"], "progress_due", return_value=True):
                result = self.wx["run"]()
        self.assertTrue(result["cancelled"])
        partial = Path(result["output"])
        self.assertTrue((partial / "未完成.partial").is_file())
        copied, = partial.glob("*/聊天文件/图片/*")
        self.assertEqual(copied.suffix, ".partial")
        self.assertLess(copied.stat().st_size, photo.stat().st_size)
        self.assertFalse((partial / "汇总资料（请保留）/WeChatExport.json").exists())

    def test_dictionary_need_is_distinct_from_other_decode_errors(self):
        reasons = iter(("需要 Zstd 字典（编号 5）", "未识别的二进制内容"))
        with patch.object(sys, "argv", self.arguments), redirect_stderr(StringIO()), \
                patch.dict(self.wx["run"].__globals__, decode_body=lambda b: ("", next(reasons), False)):
            result = self.wx["run"]()
        self.assertEqual((result["unreadable"], result["dictionaryNeeded"], result["avatarMissing"]), (2, 1, 0))

    def test_unselected_sticker_is_a_searchable_placeholder_only_with_text(self):
        table = "Chat_" + md5(b"synthetic_peer_2").hexdigest()
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.executemany(f"INSERT INTO {table} VALUES(?,?,1,?)", [
                ("<msg><emoji/></msg>", 1700000003, 47), ("<msg><img/></msg>", 1700000004, 3)])
        for part, expected in (("text", ["text", "sticker", "image"]), ("image", ["image"])):
            with self.subTest(part=part), patch.object(sys, "argv", self.arguments + ["--include", part]), \
                    redirect_stderr(StringIO()):
                result = self.wx["run"]()
                self.assertEqual((result["matchedStickers"], result["stickerMissing"]), (0, 0))
                root = Path(result["output"])
                index = json.loads((root / "汇总资料（请保留）/index.js").read_text().split("=", 1)[1].strip()[:-1])
                chunk = root / index["chats"][0]["folder"] / "归档资料（请保留）" / index["chats"][0]["id"] / "0.js"
                messages = json.loads(chunk.read_text().split(",", 2)[2].strip()[:-2])
                self.assertEqual([row["k"] for row in messages], expected)
                if part == "text":
                    self.assertNotIn("mediaFilter", index)
                    self.assertEqual(messages[1]["missing"], "未勾选此类文件")
                self.assertFalse(list(root.glob("*/聊天文件")))

    def test_sticker_files_are_only_read_for_requested_digests(self):
        assets_type = self.wx["sibling"]("local_assets").LocalAssets
        images = self.wx["sibling"]("local_images")
        folder = self.home / "Emoticon"
        folder.mkdir()
        gif = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
        other = gif[:13] + b"\x10" + gif[14:]
        first, second = md5(gif).hexdigest(), md5(other).hexdigest()
        (folder / f"{first}.gif").write_bytes(gif)
        (folder / f"{second}.gif").write_bytes(gif)   # Wrong bytes under a plausible name.
        (folder / "package.bin").write_bytes(other)    # Correct bytes without a hint.
        row = {"id": "a.b", "kind": "person"}
        with patch.object(images, "iter_payloads", wraps=images.iter_payloads) as reads, \
                patch.dict(self.wx, sibling=lambda _: images), redirect_stderr(StringIO()):
            assets = assets_type(self.wx, self.source, True, None, self.home, {}, {"a"}, False, True)
            self.assertEqual(reads.call_count, 0)

            def sticker(key):
                item = {}
                assets.message(self.output, row, item, f'<emoji md5="{key}"/>', 47)
                return item

            self.assertIn("missing", sticker(""))
            self.assertEqual(reads.call_count, 0)
            self.assertEqual((self.output / sticker(first)["src"]).read_bytes(), gif)
            self.assertEqual(reads.call_count, 1)
            self.assertEqual((self.output / sticker(second)["src"]).read_bytes(), other)
            self.assertEqual(assets.matched, 2)

    def test_sticker_package_reuses_the_index_but_rechecks_content_and_account(self):
        folder = self.home / "Emoticon"
        folder.mkdir()
        gif = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
        other = gif[:13] + b"\x10" + gif[14:]
        first, second = md5(gif).hexdigest(), md5(other).hexdigest()
        package = folder / "images.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("first.gif", gif)
            archive.writestr("second.gif", other)
        with redirect_stderr(StringIO()):
            assets = self.wx["sibling"]("local_assets").LocalAssets(
                self.wx, self.source, True, None, self.home, {}, {"a"}, False, True)
        self.assertEqual(assets.sticker("a", first), gif)
        self.assertIsNone(assets.sticker("b", second))
        self.assertEqual(assets.sticker("a", second), other)
        package.write_bytes(gif)
        self.assertIsNone(assets.sticker("a", second))

    def test_database_selection_never_scans_the_parent_for_media(self):
        table = "Chat_" + md5(b"synthetic_peer_2").hexdigest()
        with closing(sqlite3.connect(self.source / "message_1.sqlite")) as db, db:
            db.executemany(f"INSERT INTO {table} VALUES(?,?,1,?)", [
                ("<msg><emoji/></msg>", 1700000003, 47), ("<msg><img/></msg>", 1700000004, 3)])
        iterdir = Path.iterdir

        def scoped(folder):
            self.assertNotEqual(folder, self.home)
            return iterdir(folder)

        with patch.object(Path, "iterdir", scoped), patch.object(os, "walk", side_effect=AssertionError), \
                patch.object(sys, "argv", self.arguments + ["--include", "image", "--avatars", "--stickers"]), \
                redirect_stderr(StringIO()):
            result = self.wx["run"]()
        self.assertEqual((result["missing"], result["stickerMissing"], result["avatarMissing"]), (1, 1, 1))
        self.assertFalse(list(Path(result["output"]).glob("*/聊天文件")))

    def test_failed_seal_keeps_marker_and_completed_messages(self):
        seal = self.wx["integrity"].seal
        def fail_overview(path, api, summary, **kwargs):
            if summary["version"] == 2:
                raise OSError("synthetic write failure")
            return seal(path, api, summary, **kwargs)
        with patch.object(self.wx["integrity"], "seal", side_effect=fail_overview), \
                patch.object(sys, "argv", self.arguments), redirect_stderr(StringIO()), self.assertRaises(OSError):
            self.wx["run"]()
        partial, = self.output.iterdir()
        self.assertTrue((partial / "未完成.partial").is_file())
        self.assertTrue((partial / "汇总资料（请保留）/index.js").is_file())
        self.assertEqual(len(list(partial.glob("*/*.txt"))), 2)
        self.assertEqual(self.before, snapshot(self.source))

    def test_gui_stop_before_start_and_retry(self):
        command = [sys.executable, "-I", "-B", *self.gui]
        cancelled = subprocess.run(command, input=self.selection, capture_output=True,
                                   text=True, timeout=20, check=True)
        self.assertEqual(json.loads(cancelled.stdout), {"cancelled": True})
        self.assert_progress_private(cancelled.stderr)
        self.assertFalse(list(self.output.iterdir()))

        # The app keeps stdin open until the exporter has returned its result.
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as process:
            process.stdin.write(self.selection)
            process.stdin.flush()
            try:
                process.wait(timeout=20)
            finally:
                if process.poll() is None:
                    process.kill()
            stdout, stderr = process.communicate(timeout=5)
        self.assertEqual(process.returncode, 0)
        self.assert_progress_private(stderr)
        result = json.loads(stdout)
        self.assertEqual(result["messages"], 2)
        self.assertFalse((Path(result["output"]) / "未完成.partial").exists())
        self.assertEqual(self.before, snapshot(self.source))

    def test_gui_stop_during_export_and_sealing(self):
        for stage, completed in (("正在导出 2/2", 1), ("正在生成本地归档校验值", 2), ("正在整理各个聊天", 2)):
            with self.subTest(stage=stage), self.gui_input() as sender:
                def stop_at_stage(line):
                    self.wx["log"](line)
                    if line.startswith(stage):
                        sender.close()

                with patch.dict(self.wx["run"].__globals__, log=stop_at_stage):
                    result = self.wx["run"]()
                self.assertTrue(result["cancelled"])
                partial = Path(result["output"])
                self.assertTrue((partial / "未完成.partial").is_file())
                self.assertFalse((partial / "汇总资料（请保留）/WeChatExport.json").exists())
                self.assertEqual(len(list(partial.glob("*/*.txt"))), completed)
        self.assertEqual(len(list(self.output.iterdir())), 3)

    def test_gui_stop_while_waiting_for_converter(self):
        communicate = subprocess.Popen.communicate
        children = []
        with self.gui_input() as sender:
            def stop(process, *args, **kwargs):
                children.append(process)
                sender.close()
                return communicate(process, *args, **kwargs)

            def convert(*args):
                self.wx["_preview_run"]([sys.executable, "-I", "-B", "-c",
                                         "import time; time.sleep(10)"], timeout=3)

            with patch.object(subprocess.Popen, "communicate", stop), \
                    patch.dict(self.wx["run"].__globals__, emit_chunk=convert):
                result = self.wx["run"]()
        self.assertTrue(result["cancelled"])
        self.assertTrue((Path(result["output"]) / "未完成.partial").exists())
        child, = children
        self.assertIsNotNone(child.returncode)

    def test_gui_stop_after_completion_keeps_success(self):
        unlink = Path.unlink
        with self.gui_input() as sender:
            def finish(path, *args, **kwargs):
                unlink(path, *args, **kwargs)
                if path.name == "未完成.partial" and path.parent.parent == self.output:
                    sender.close()

            with patch.object(Path, "unlink", finish):
                result = self.wx["run"]()
            self.assertTrue(sender.closed)
        self.assertEqual(result["messages"], 2)
        self.assertTrue((Path(result["output"]) / "汇总资料（请保留）/WeChatExport.json").is_file())

    def test_stop_after_first_chat_and_retry(self):
        def space(_):
            # Inject a drop after the first finished TXT. No large files are created.
            finished = any(self.output.glob("*/*/*.txt"))
            return SimpleNamespace(free=RESERVE-1 if finished else RESERVE+1024**3)

        progress = StringIO()
        with patch.object(shutil, "disk_usage", side_effect=space), patch.object(sys, "argv", self.arguments):
            with redirect_stderr(progress), self.assertRaises(self.wx["Problem"]):
                self.wx["run"]()
        self.assert_progress_private(progress.getvalue())
        partial, = self.output.iterdir()
        self.assertTrue((partial / "未完成.partial").is_file())
        self.assertFalse((partial / "汇总资料（请保留）/index.js").exists())
        transcript, = partial.glob("*/*.txt")
        self.assertIn("PrivateBody2", transcript.read_text(encoding="utf-8"))
        self.assertEqual(len(list(partial.glob("*/归档资料（请保留）/*/0.js"))), 1)
        self.assertEqual(self.before, snapshot(self.source))
        saved = snapshot(partial)

        retry = subprocess.run([sys.executable, "-I", "-B", *self.arguments], cwd=self.home,
                               capture_output=True, text=True, timeout=20, check=True)
        self.assert_progress_private(retry.stderr)
        result = json.loads(retry.stdout)
        self.assertEqual((result["chats"], result["messages"]), (2, 2))
        complete = Path(result["output"])
        self.assertNotEqual(complete, partial)
        self.assertTrue((complete / "汇总资料（请保留）/index.js").is_file())
        self.assertFalse(list(complete.rglob("*.partial")))
        self.assertFalse(complete.stat().st_mode & 0o077)
        self.assertEqual(saved, snapshot(partial))
        self.assertEqual(self.before, snapshot(self.source))


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1].endswith("wechat_txt.py"):
        PROGRAM = Path(sys.argv.pop()).resolve(strict=True)
    unittest.main(verbosity=2)
