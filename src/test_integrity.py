"""Invented messages only. Exercise the CLI in a disposable home, never the user's cache."""
from contextlib import closing
import datetime
import hashlib
import json
import os
from pathlib import Path
import plistlib
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


PROGRAM = Path(__file__).resolve().with_name("wechat_txt.py")
GROUP = "test_251@chatroom"
TABLE = "Chat_" + hashlib.md5(GROUP.encode()).hexdigest()
CHECK = "WeChatExport.json"
SECRET = "SYNTHETIC_SYSTEM_FIELD"


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), TMPDIR=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root / "Input"
        self.db = self.source / "DB" / "message_1.sqlite"
        self.db.parent.mkdir(parents=True)
        self.output = self.root / "Archive"
        self.output.mkdir()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE Friend(userName TEXT,remark TEXT)")
            db.executemany("INSERT INTO Friend VALUES(?,?)",
                           [(GROUP, "TestGroup"), ("member_a", "Twin"), ("member_b", "Twin")])
            db.execute(f"CREATE TABLE {TABLE}(Message TEXT,CreateTime INTEGER,Des INTEGER,Type INTEGER,MesLocalID INTEGER)")
            db.execute(f"INSERT INTO {TABLE} VALUES(?,1700000000,1,1,1)", ("member_a:\nTestBody",))

    def call(self, action, *args, ok=True):
        cmd = [sys.executable, "-I", "-B", str(PROGRAM), action, "--source", str(self.source),
               "--output", str(self.output), *map(str, args)]
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=self.root, timeout=20)
        self.assertEqual(p.returncode, 0 if ok else 1, action)
        data = json.loads(p.stdout)
        for text in (p.stderr, data.get("error", ""), data.get("message", "")):
            for marker in (SECRET, "TestGroup", "TestBody", "member_a", str(self.root)):
                self.assertNotIn(marker, text)
        return data

    def export(self, formats="html,txt"):
        # This fixture is also stripped down to simulate pre-manifest archives.
        return Path(self.call("export", "--all", "--formats", formats, "--layout", "classic")["output"])

    def verify(self, folder, ok=True):
        return self.call("verify", "--folder", folder, ok=ok)

    def test_member_filter_uses_chat_local_ordinals_not_names(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,?,?,?,?)",[
                ("member_b:\nSecond",1700000001,1,1,2),
                ("member_a*#*\nThird",1700000002,1,1,3),
                ("member_b:\nLiteral",1700000003,0,1,4),
                ("No author",1700000004,1,1,5),
                ("member_a:\nNotice",1700000005,1,10000,6)])
        folder=self.export("html")
        payload=next(folder.glob("data/*/0.js")).read_text().strip()
        rows=json.loads(payload.split(",",2)[2][:-2])
        self.assertEqual([r.get("member") for r in rows],[1,2,1,None,0,None])
        self.assertEqual([r["who"] for r in rows[:3]],["Twin"]*3)
        self.assertNotIn("member_a",str(rows[:3]))
        self.assertNotIn("member_b",str(rows[:3]))
        self.assertIn("member_b:",rows[3]["text"])
        self.verify(folder)

    def test_export_rejects_backups_and_prior_archives_as_destinations(self):
        old = self.export()
        another = self.root / "other"
        another.mkdir()
        (another / "Manifest.db").touch()
        nested = another / "sub"
        nested.mkdir()
        interrupted = self.root / "partial"
        interrupted.mkdir()
        (interrupted / "未完成.partial").touch()
        default = self.root / "Library/Application Support/MobileSync/Backup"
        default.mkdir(parents=True)
        link = self.root / "linked"
        link.symlink_to(old / "data")
        for folder in (old, old / "data", link, another, nested, self.source, interrupted, default):
            with self.subTest(case=folder.name):
                self.assertIn("error", self.call("export", "--all", "--output", folder, ok=False))
                self.assertTrue(self.call("destination", "--output", folder)["problem"])
        self.assertEqual(self.verify(old)["mode"], "checksum")
        self.assertEqual(self.call("destination")["problem"], "")
        self.assertEqual(list(nested.iterdir()), [])

    def test_backup_picker_reads_only_immediate_backup_metadata(self):
        root = self.root / "Backup"
        root.mkdir()
        self.assertEqual(self.call("backups", "--source", root)["items"], [])
        for name in ("older", "recent", "unknown", "nested/device"):
            folder = root / name
            folder.mkdir(parents=True)
            # A choice can be listed without opening the database or reading any conversations.
            (folder / "Manifest.db").write_bytes(b"unreadable synthetic database")
        (root / "recent/Info.plist").write_bytes(plistlib.dumps({
            "Device Name": "Demo\nPhone", "Product Version": "18.5", "Serial Number": SECRET,
            "Last Backup Date": datetime.datetime(2025, 1, 1, 12)
        }, fmt=plistlib.FMT_BINARY))
        (root / "recent/Manifest.plist").write_bytes(plistlib.dumps({"IsEncrypted": True}))
        (root / "older/Info.plist").write_bytes(plistlib.dumps({"Display Name": "Demo Phone"}))
        (root / "older/Status.plist").write_bytes(plistlib.dumps({"Date": datetime.datetime(2024, 1, 1)}))
        (root / "unknown/Info.plist").write_bytes(b"broken")
        (root / "unknown/Manifest.plist").symlink_to(root / "recent/Manifest.plist")
        (root / "link").symlink_to(root / "older")
        result = self.call("backups", "--source", root)
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertNotIn(str(root), json.dumps(result))
        recent, older, unknown = result["items"]
        self.assertEqual([v["folder"] for v in result["items"]], ["recent", "older", "unknown"])
        self.assertEqual((recent["name"], recent["date"], recent["version"], recent["encrypted"]),
                         ("Demo Phone", 1735732800, "18.5", True))
        self.assertEqual((older["name"], older["date"]), ("Demo Phone", 1704067200))
        self.assertFalse(unknown["encrypted"])
        self.assertIsNone(unknown["date"])
        one, = self.call("backups", "--source", root / "older")["items"]
        self.assertEqual(one["folder"], "")
        for manual in (self.source, self.source / "DB"):
            raw, = self.call("backups", "--source", manual)["items"]
            self.assertTrue(raw["raw"])
            self.assertEqual(raw["folder"], "")

    def test_backup_picker_distinguishes_access_from_missing_or_broken(self):
        choices = runpy.run_path(str(PROGRAM))["backup_choices"]
        root = self.root / "Backup"
        self.assertEqual(choices(root), {"items": [], "needsAccess": False})
        root.mkdir()
        with patch.object(Path, "iterdir", side_effect=PermissionError()):
            self.assertTrue(choices(root)["needsAccess"])
        with patch.object(Path, "iterdir", side_effect=OSError()):
            failed = choices(root)
            self.assertFalse(failed["needsAccess"])
            self.assertEqual(failed["issue"], "unreadable")
        link = self.root / "link"
        link.symlink_to(root)
        self.assertFalse(choices(link)["needsAccess"])
        self.assertEqual(choices(link)["issue"], "link")

        for name in ("accessible", "blocked"):
            (root / name).mkdir()
            (root / name / "Manifest.db").touch()
        file_ok = choices.__globals__["file_ok"]

        def restricted(path):
            if path.parent.name == "blocked":
                raise PermissionError()
            return file_ok(path)

        with patch.dict(choices.__globals__, file_ok=restricted):
            result = choices(root)
        self.assertFalse(result["needsAccess"])
        self.assertEqual(result["issue"], "partial")
        self.assertEqual([item["folder"] for item in result["items"]], ["accessible"])

    def legacy(self, folder):
        (folder / CHECK).unlink(missing_ok=True)
        index = folder / "data/index.js"
        doc = json.loads(index.read_text().split("=", 1)[1].strip()[:-1])
        doc.pop("integrityVersion", None)
        doc.pop("sourceSalt", None)
        for chat in doc["chats"]:
            chat.pop("sourceDigest", None)
        index.write_text("window.WXIndex=" + json.dumps(doc) + ";\n")

    def test_incomplete_database_and_table_are_not_decode_failures(self):
        (self.db.parent / "message_2.sqlite").write_bytes(b"invalid fixture")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("CREATE TABLE Chat_" + "1"*32 + "(Message TEXT)")
        index = self.call("index")
        diagnostic = self.call("diagnose", "--all")
        result = self.call("export", "--all", "--formats", "html,txt")
        folder = Path(result["output"])
        self.assertEqual((diagnostic["total"], diagnostic["skipped"]), (1, 0))
        self.assertFalse((folder / "未完成.partial").exists())
        for response in (index, diagnostic, result, self.verify(folder)):
            self.assertEqual(response["sourceIssues"], {"databases": 1, "tables": 1, "wal": 0})
            self.assertIn("来源", response["sourceWarning"])
        self.assertTrue(diagnostic["warnings"])
        self.assertIn("来源", self.verify(folder)["message"])
        # The app passes an explicit ID list even when all visible chats are selected.
        sid = index["sessions"][0]["id"]
        for action in ("diagnose", "export"):
            selected = self.call(action, "--id", sid)
            self.assertEqual(selected["sourceIssues"], index["sourceIssues"])

    def test_missing_manifest_wal(self):
        name = "a"*40
        (self.source / "aa").mkdir()
        self.db.rename(self.source / "aa" / name)
        with closing(sqlite3.connect(self.source / "Manifest.db")) as db, db:
            db.execute("CREATE TABLE Files(fileID TEXT,relativePath TEXT,domain TEXT)")
            path = "Documents/fixture/DB/message_1.sqlite"
            db.executemany("INSERT INTO Files VALUES(?,?,'AppDomain-com.tencent.xin')",
                           [(name, path), ("b"*40, path+"-wal")])
        result = self.call("diagnose", "--all")
        self.assertEqual(result["sourceIssues"]["wal"], 1)
        self.assertIn("WAL", result["sourceWarning"])

    def test_system_xml_is_not_exported(self):
        plain = "<code>literal text</code>"
        dangerous = f'<sysmsg><hidden aeskey="{SECRET}"/></sysmsg>'
        items = [(plain, 1), ("普通通知", 10000),
                 ("<sysmsg><plain>通知正文</plain></sysmsg>", 10002),
                 ("<sysmsg><replacemsg><![CDATA[撤回提示]]></replacemsg></sysmsg>", 10000),
                 (dangerous, 10000), (f"<sysmsg><plain><![CDATA[{dangerous}]]></plain></sysmsg>", 10002),
                 (dangerous.replace("<", "&lt;").replace(">", "&gt;"), 10000),
                 (f"<sysmsg><hidden>{SECRET}", 10002),
                 (dangerous, 65536+10000)]
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,?,0,?,?)",
                           [(s, 1700000000+i, t, i) for i, (s, t) in enumerate(items, 2)])
        folder = self.export()
        for file in [*folder.rglob("*.js"), *folder.glob("*.txt"), folder / CHECK]:
            self.assertNotIn(SECRET, file.read_text())
        txt = next(folder.glob("*.txt")).read_text()
        for value in (plain, "普通通知", "通知正文", "撤回提示"):
            self.assertIn(value, txt)
        self.assertEqual(txt.count("[系统通知]"), 5)

    def test_enhance_rejects_changed_sender_even_with_same_display_name(self):
        folder = self.export()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"UPDATE {TABLE} SET Message=?", ("member_b:\nTestBody",))
        self.call("enhance", "--avatars", "--folder", folder, ok=False)
        self.assertEqual(list(self.output.iterdir()), [folder])

    def test_legacy_changed_body_is_rejected(self):
        folder = self.export()
        self.legacy(folder)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"UPDATE {TABLE} SET Message=?", ("member_a:\nchanged",))
        self.call("enhance", "--avatars", "--folder", folder, ok=False)
        self.assertEqual(list(self.output.iterdir()), [folder])

    def test_legacy_ambiguous_sender_skips_without_guessing(self):
        folder = self.export()
        self.legacy(folder)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"UPDATE {TABLE} SET Message=?", ("member_b:\nTestBody",))
        result = self.call("enhance", "--avatars", "--folder", folder)
        self.assertEqual(result["uncertain"], 1)
        self.assertIn("跳过", result["message"])
        self.assertEqual(result["stats"][0]["groupAvatars"], 0)
        self.assertIsNone(self.verify(result["outputs"][0])["sourceIssues"])

    def test_summary_changes_and_coverage_are_checked(self):
        folder = self.export()
        manifest = folder / CHECK
        document = json.loads(manifest.read_text())
        document["sourceIssues"]["tables"] += 1
        manifest.write_text(json.dumps(document))
        self.verify(folder, ok=False)
        manifest.write_text("[]")
        self.verify(folder, ok=False)

    def test_checksums_for_txt_html_and_enhanced_copy(self):
        for formats in ("txt", "html", "html,txt"):
            with self.subTest(formats=formats):
                folder = self.export(formats)
                report = self.verify(folder)
                self.assertEqual(report["mode"], "checksum")
                self.assertEqual((report["chats"], report["messages"]), (1, 1))
                for marker in ("TestGroup", "TestBody", str(self.root), "member_a"):
                    self.assertNotIn(marker, (folder / CHECK).read_text())
                if "html" in formats:
                    copy = self.call("enhance", "--avatars", "--folder", folder)
                    self.assertEqual(self.verify(copy["outputs"][0])["mode"], "checksum")
                (folder / ".DS_Store").write_bytes(b"synthetic finder data")
                self.verify(folder)
                file = next(folder.glob("*.txt")) if "txt" in formats else next(folder.glob("data/*/0.js"))
                file.write_bytes(file.read_bytes().replace(b"TestBody", b"FakeBody"))
                self.verify(folder, ok=False)
                if "html" in formats:
                    self.call("enhance", "--avatars", "--folder", folder, ok=False)
                    self.call("repair", "--folder", folder, ok=False)

    def test_legacy_structure_missing_media_and_invalid_chunks(self):
        folder = self.export()
        (folder / CHECK).unlink()
        self.verify(folder, ok=False)
        self.legacy(folder)
        self.assertEqual(self.verify(folder)["mode"], "structure")
        chunk, = folder.glob("data/*/0.js")
        valid = chunk.read_text()
        for broken in (valid+"alert(1)", valid.replace('"text":', '"text":null,"text":'),
                       valid.replace('"text":', '"avatar":"media/avatars/missing.jpg","text":'),
                       valid.replace('"text":', '"src":"media/../index.html","text":'),
                       valid[:valid.index("[")] + "[]);"):
            chunk.write_text(broken)
            self.verify(folder, ok=False)
        chunk.write_text(valid)
        (folder / "external").symlink_to(self.db)
        self.verify(folder, ok=False)
        (folder / "external").unlink()
        (folder / "未完成.partial").touch()
        self.assertIn("未完成", self.verify(folder, ok=False)["error"])


class MaintenanceTests(unittest.TestCase):
    # Share the synthetic fixture without inheriting unrelated test methods.
    setUp = IntegrityTests.setUp
    call = IntegrityTests.call
    export = IntegrityTests.export
    verify = IntegrityTests.verify
    legacy = IntegrityTests.legacy

    def test_upgrade_existing_web_to_separate_searchable_copy(self):
        folder = self.export()
        current = self.call("upgrade", "--folder", folder)
        self.assertEqual((current["mode"],current["outputs"]),("current",[]))
        self.legacy(folder)
        (folder/"index.html").write_text("<script>throw Error('legacy template must not run')</script>")
        (folder/"media").mkdir(exist_ok=True)
        (folder/"media"/"sample.bin").write_bytes(b"synthetic attachment")
        original={p.relative_to(folder):p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        for _ in range(2):
            copy, = self.call("upgrade", "--folder", folder)["outputs"]
            copy=Path(copy)
            self.assertEqual(copy.parent,folder.parent)
            self.assertNotEqual(copy,folder)
            self.assertEqual((copy/"index.html").read_bytes(),PROGRAM.with_name("index.html").read_bytes())
            self.assertEqual((copy/"media"/"sample.bin").read_bytes(),b"synthetic attachment")
            self.assertEqual(next(copy.glob("*.txt")).read_bytes(),next(folder.glob("*.txt")).read_bytes())
            self.assertEqual(self.verify(copy)["mode"],"checksum")
            self.assertEqual(original,{p.relative_to(folder):p.read_bytes() for p in folder.rglob("*") if p.is_file()})
        self.assertEqual(len(list(self.output.iterdir())),3)

    def test_upgrade_rejects_tampering_and_non_archives(self):
        folder=self.export()
        (folder/"index.html").write_bytes(b'old')
        self.call("upgrade","--folder",folder,ok=False)
        self.legacy(folder)
        chunk=next(folder.glob("data/*/0.js"))
        chunk.write_text(chunk.read_text()+"alert(1)")
        self.call("upgrade","--folder",folder,ok=False)
        self.call("upgrade","--folder",self.export("txt"),ok=False)
        self.assertEqual(len(list(self.output.iterdir())),2)

    def test_filtered_archive_matches_only_its_own_messages(self):
        # The conversation also contains an ordinary message. The filter must
        # be applied before comparing counts, individual fields and digests.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,?,1,?,?)",
                           [("member_a:\nPicture", 1700000001, 3, 2),
                            ("member_a:\nSticker", 1700000002, 47, 3)])
        result = self.call("export", "--all", "--include", "image", "--stickers",
                           "--formats", "html,txt")
        source = Path(result["output"])
        self.assertEqual(result["messages"], 2)
        txt, = source.glob("*.txt")
        before = txt.read_bytes()
        original = source
        for _ in range(2):
            response = self.call("enhance", "--avatars", "--folder", original)
            copy = Path(response["outputs"][0])
            self.assertEqual((copy / txt.name).read_bytes(), before)
            self.assertEqual(self.verify(copy)["messages"], 2)
            index = json.loads((copy / "归档资料（请保留）/index.js").read_text().split("=", 1)[1].strip()[:-1])
            self.assertEqual(index["mediaFilter"], ["image", "sticker"])
            original = copy
        # Identical displayed names and the same count must not mask a sender change.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"UPDATE {TABLE} SET Message=? WHERE Type=3", ("member_b:\nPicture",))
        self.call("enhance", "--avatars", "--folder", source, ok=False)
        self.assertEqual(txt.read_bytes(), before)
        self.assertEqual(len(list(self.output.iterdir())), 3)

    def test_old_subset_explains_why_it_cannot_be_enhanced(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"INSERT INTO {TABLE} VALUES('picture',1700000001,1,3,2)")
        folder = Path(self.call("export", "--all", "--include", "image", "--formats", "html", "--layout", "classic")["output"])
        self.legacy(folder)
        index = folder / "data/index.js"
        doc = json.loads(index.read_text().split("=", 1)[1].strip()[:-1])
        doc.pop("mediaFilter", None)
        index.write_text("window.WXIndex=" + json.dumps(doc) + ";\n")
        failure = self.call("enhance", "--avatars", "--folder", folder, ok=False)
        self.assertIn("重新导出", failure["error"])
        self.assertEqual(list(self.output.iterdir()), [folder])

    def test_appledouble_does_not_change_txt_count_or_get_copied(self):
        for formats in ("txt", "html,txt"):
            folder = self.export(formats)
            txt, = folder.glob("*.txt")
            sidecar = folder / ("._" + txt.name)
            sidecar.write_bytes(b"\xff\x00Finder")
            self.assertEqual(self.verify(folder)["mode"], "checksum")
            if formats == "txt":
                for command in (("enhance", "--avatars"), ("repair",)):
                    self.assertIn("TXT", self.call(*command, "--folder", folder, ok=False)["error"])
            else:
                result = self.call("enhance", "--avatars", "--folder", folder)
                self.assertFalse((Path(result["outputs"][0]) / sidecar.name).exists())

    def test_unlisted_chunks_and_orphan_source_information_are_rejected(self):
        folder = self.export()
        (folder / CHECK).unlink()
        index = folder / "data/index.js"
        doc = json.loads(index.read_text().split("=", 1)[1].strip()[:-1])
        doc.pop("integrityVersion")
        doc.pop("sourceSalt")
        index.write_text("window.WXIndex=" + json.dumps(doc) + ";\n")
        self.verify(folder, ok=False)
        self.legacy(folder)
        chunk, = folder.glob("data/*/0.js")
        (chunk.parent / "._1.js").write_bytes(b"Finder")
        self.verify(folder)
        (chunk.parent / "1.js").write_bytes(chunk.read_bytes())
        self.verify(folder, ok=False)

    def test_batch_enhance_does_not_discard_good_archives(self):
        damaged = self.export()
        (damaged / CHECK).write_text("not a manifest")
        good = self.export()
        result = self.call("enhance", "--avatars", "--folder", damaged, "--folder", good)
        self.assertEqual(result["errors"], 1)
        self.assertEqual(len(result["outputs"]), 1)
        self.assertIn("第 1 份", result["message"])
        self.assertEqual(self.verify(result["outputs"][0])["messages"], 1)

    def test_enhancement_never_writes_inside_another_archive(self):
        outer = self.export()
        inner = self.export().rename(outer / "Nested")
        before = set(outer.iterdir())
        self.call("enhance", "--avatars", "--folder", inner, ok=False)
        self.assertEqual(set(outer.iterdir()), before)

    def test_no_maintenance_through_an_ancestor_link(self):
        folder = self.export()
        alias = self.root / "Alternate"
        alias.symlink_to(self.output, target_is_directory=True)
        for command in (("verify",), ("enhance", "--avatars"), ("repair",), ("upgrade",)):
            self.call(*command, "--folder", alias / folder.name, ok=False)
        self.assertEqual(list(self.output.iterdir()), [folder])

    def test_enhance_checks_the_source_selected_in_the_app(self):
        folder = self.export()
        token = self.call("index")["sourceToken"]
        # The selected conversation is unchanged; the source database is not.
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("INSERT INTO Friend VALUES ('another', 'Another')")
        rejected = self.call("enhance", "--source-token", token, "--folder", folder, "--avatars", ok=False)
        self.assertIn("变化", rejected["error"])
        self.assertEqual(list(self.output.iterdir()), [folder])

    def test_unreadable_account_does_not_block_a_separate_backup_copy(self):
        ids = []
        with closing(sqlite3.connect(self.source / "Manifest.db")) as db, db:
            db.execute("CREATE TABLE Files(fileID TEXT,relativePath TEXT,domain TEXT)")
            for name in ("first", "second"):
                fid = hashlib.sha1(name.encode()).hexdigest()
                dest = self.source / fid[:2] / fid
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes(self.db.read_bytes())
                account = f"Documents/{name}"
                domain = "AppDomain-com.tencent.xin"
                db.execute("INSERT INTO Files VALUES (?,?,?)", (fid, account + "/DB/message_1.sqlite", domain))
                tag = hashlib.sha256((domain + "/" + account).encode()).hexdigest()[:12]
                ids.append(tag + "." + TABLE[5:])
        originals = [Path(self.call("export", "--id", sid, "--formats", "html")["output"]) for sid in ids]
        dest.unlink()  # The second synthetic account loses its only shard.
        result = self.call("enhance", "--avatars", "--folder", originals[0], "--folder", originals[1])
        self.assertEqual((result["errors"], len(result["outputs"])), (1, 1))
        self.assertIn("第 2 份", result["message"])
        self.assertEqual(self.verify(result["outputs"][0])["sourceWarning"], "")

    def test_cancelling_read_only_verification_never_changes_the_archive(self):
        folder = self.export()
        api = runpy.run_path(str(PROGRAM))
        tool = api["integrity"]
        arguments = [str(PROGRAM), "verify", "--folder", str(folder), "--cancel-on-eof"]
        before = {p: hashlib.sha256(p.read_bytes()).digest() for p in folder.rglob("*") if p.is_file()}
        for phase in ("_digest", "inspect_archive"):
            with self.subTest(phase=phase):
                original = getattr(tool, phase)
                read, write = os.pipe()
                with os.fdopen(read) as stream, os.fdopen(write, "w") as sender:
                    def stop(*args, **kwargs):
                        if phase == "_digest":
                            sender.close()
                        result = original(*args, **kwargs)
                        sender.close()
                        return result

                    with patch.object(sys, "argv", arguments), patch.object(sys, "stdin", stream), \
                            patch.object(tool, phase, stop), patch.object(tool, "read_chunk") as read_chunk:
                        self.assertEqual(api["run"](), {"cancelled": True})
                        read_chunk.assert_not_called()
        self.assertEqual({p: hashlib.sha256(p.read_bytes()).digest()
                          for p in folder.rglob("*") if p.is_file()}, before)
        self.assertEqual(self.verify(folder)["mode"], "checksum")

    def test_message_source_cannot_claim_other_asset_roles(self):
        api = runpy.run_path(str(PROGRAM))
        self.addCleanup(api["decoder"].close)
        for layout in (api["naming"].CLASSIC, api["naming"].SINGLE):
            for role in ("avatar", "poster", "raw"):
                with self.subTest(single=layout.single, role=role):
                    leaf = "a"*32+".jpg" if role == "avatar" or not layout.single else "时间未知 · 图片 · 000001.jpg"
                    relative = "/".join((*layout.area("sample", role), leaf))
                    sizes = {relative: 20}
                    validate = api["integrity"]._media
                    validate(self.root, {role: relative}, "sample", (role,), sizes, layout)
                    with self.assertRaises(ValueError):
                        validate(self.root, {"k": role, "src": relative}, "sample", ("src",), sizes, layout)

    def test_filter_evidence_is_complete_and_canonical(self):
        tool = runpy.run_path(str(PROGRAM))["integrity"]
        evidence = dict(chats=[dict(sourceDigest="a" * 64)], sourceSalt="0" * 32)
        tool._check_provenance(dict(evidence, mediaFilter=["file", "sticker"]), {})
        for kinds in ([], ["image", "image"], "image", ["text"], ["sticker", "file"], [None], [{}]):
            with self.assertRaises(tool.CheckFailed):
                tool._check_provenance(dict(evidence, mediaFilter=kinds), {})
        with self.assertRaises(tool.CheckFailed):
            tool._check_provenance(dict(chats=[{}], mediaFilter=["image"]), {})

    def test_legacy_display_name_cannot_impersonate_a_member_id(self):
        import base64
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE Friend SET remark='member_b' WHERE userName='member_a'")
            db.execute("DELETE FROM Friend WHERE userName='member_b'")
        folder = self.export("html")
        self.legacy(folder)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute(f"UPDATE {TABLE} SET Message=?", ("member_b:\nTestBody",))
        photos = self.source / "HeadImg"
        photos.mkdir()
        synthetic = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
        (photos / (hashlib.md5(b"member_b").hexdigest() + ".gif")).write_bytes(synthetic)
        result = self.call("enhance", "--avatars", "--folder", folder)
        self.assertEqual(result["stats"][0]["groupAvatars"], 0)
        self.assertEqual(result["uncertain"], 1)
        self.assertFalse((Path(result["outputs"][0]) / "media/avatars").exists())
        fresh = self.export("html")
        confirmed = self.call("enhance", "--avatars", "--folder", fresh)
        self.assertEqual(confirmed["stats"][0]["groupAvatars"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
