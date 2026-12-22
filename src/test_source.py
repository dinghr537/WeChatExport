"""Read-only source discovery and GUI handoff tests, using generated data only."""
from contextlib import closing, redirect_stderr
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import plistlib
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


PROGRAM = Path(__file__).with_name("wechat_txt.py").resolve()
TABLE = "Chat_" + hashlib.md5(b"synthetic").hexdigest()


class SourceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), TMPDIR=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.db = self.root / "DB"
        self.db.mkdir()
        self.dest = self.root / "dest"
        self.dest.mkdir()
        self.wx = runpy.run_path(str(PROGRAM))

    def shard(self, name, rows):
        with closing(sqlite3.connect(self.db / name)) as db, db:
            db.execute(f"CREATE TABLE {TABLE}(Message TEXT, CreateTime, MesLocalID, Type INTEGER, Des INTEGER)")
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,?,?,1,1)", rows)

    def cli(self, action, *args, ok=True, selection=None):
        result = subprocess.run([sys.executable, "-I", "-B", PROGRAM, action, "--source", self.db,
                                 "--output", self.dest, *args], text=True, capture_output=True,
                                input=json.dumps(selection), cwd=self.root, timeout=15)
        self.assertEqual(result.returncode, 0 if ok else 1, action)
        data = json.loads(result.stdout)
        for text in (result.stderr, data.get("error", "")):
            self.assertNotIn(str(self.root), text)
            self.assertNotIn(TABLE, text)
        return data

    def test_mixed_timestamp_order(self):
        self.shard("message_1.sqlite", [("late", 1700000002, 3), ("early", 1700000000100, "10"),
                                        ("mid", "1700000001", 2)])
        self.shard("message_2.sqlite", [("between", "1700000000850", 1)])
        row, = self.cli("index")["sessions"]
        self.assertEqual(row["latest"], 1700000002)
        result = self.cli("export", "--all", "--formats", "html,txt")
        path = Path(result["output"])
        index = json.loads((path/"归档资料（请保留）/index.js").read_text().split("=",1)[1].strip()[:-1])
        chat, = index["chats"]
        self.assertEqual(chat["latest"], row["latest"])
        messages = self.wx["integrity"].read_chunk(path, chat, 0, self.wx["naming"])
        self.assertEqual([m["text"] for m in messages], ["early", "between", "mid", "late"])
        txt, = path.glob("*.txt")
        self.assertEqual([line.split()[-1] for line in txt.read_text().splitlines() if line.startswith("[")],
                         ["early", "between", "mid", "late"])

    def test_unrecognized_sender_is_not_me_and_text_flags_preserve_literal_code(self):
        text = "<code>typed example</code>"
        self.shard("message.sqlite", [(text, 1700000000, 1), ("sent",1700000001,2)])
        with closing(sqlite3.connect(self.db / "message.sqlite")) as db, db:
            db.execute(f"ALTER TABLE {TABLE} ADD COLUMN IsSender INTEGER")
            db.execute(f"UPDATE {TABLE} SET Des='unknown',Type=65537 WHERE MesLocalID=1")
            db.execute(f"UPDATE {TABLE} SET Des=NULL,IsSender=1 WHERE MesLocalID=2")
        sid = self.cli("index")["sessions"][0]["id"]
        recent = self.cli("preview", selection=[sid])["messages"]
        self.assertEqual((recent[0]["who"],recent[0]["text"]), ("方向未知",text))
        self.assertEqual(recent[1]["who"],"我")
        result = self.cli("export", "--all", "--formats","html,txt")
        path = Path(result["output"])
        rows = self.wx["integrity"].read_chunk(path, {"id":sid,"count":2},0,self.wx["naming"])
        self.assertEqual([r["me"] for r in rows],[False,True])
        self.assertIn(text,next(path.glob("*.txt")).read_text())
        self.assertEqual(self.cli("enhance","--avatars","--folder",path)["errors"],0)

    def test_same_chat_replaced_since_selection(self):
        self.shard("message.sqlite", [("first", 1700000000, 1)])
        listing = self.cli("index")
        selected = [listing["sessions"][0]["id"]]
        token = listing["sourceToken"]
        self.assertEqual(self.cli("diagnose", "--source-token", token, selection=selected)["total"], 1)
        with closing(sqlite3.connect(self.db / "message.sqlite")) as db, db:
            db.execute(f"UPDATE {TABLE} SET Message='other'")
        for action in ("diagnose", "export"):
            failure = self.cli(action, "--source-token", token, selection=selected, ok=False)
            self.assertIn("重新读取", failure["error"])
        self.assertEqual(list(self.dest.iterdir()), [])
        newer = self.cli("index")["sourceToken"]
        self.assertNotEqual(newer, token)
        self.assertEqual(self.cli("export", "--source-token", newer, selection=selected)["messages"], 1)

    def test_preview_requires_one_chat_and_only_reads_a_short_tail(self):
        for i in (0, 1):
            self.shard(f"message_{i}.sqlite", [(str(j) if j < 17 else "x" * 400 + str(j), 1700000000000 + j, j)
                                                for j in range(i, 20, 2)])
        with closing(sqlite3.connect(self.db / "message_1.sqlite")) as db, db:
            other = "Chat_" + "a"*32
            db.execute(f"CREATE TABLE {other}(Message,CreateTime)")
            db.execute(f"INSERT INTO {other} VALUES('other body',1700000021)")
            db.execute(f"UPDATE {TABLE} SET Message='<sysmsg><unknown>private_tag</unknown></sysmsg>',"
                       "Type=10000 WHERE MesLocalID=19")
        index = self.cli("index")
        selected, = [row["id"] for row in index["sessions"] if row["count"]==20]
        self.assertNotIn("private_tag",json.dumps(index))
        self.cli("preview","--all",ok=False)
        self.cli("preview",selection=[row["id"] for row in index["sessions"]],ok=False)
        sample = self.cli("preview","--source-token",index["sourceToken"],selection=[selected])
        self.assertEqual(len(sample["messages"]),6)
        self.assertEqual([m["text"] for m in sample["messages"][:3]],["14","15","16"])
        self.assertTrue(all(len(m["text"])<=241 for m in sample["messages"]))
        self.assertNotIn("other body",json.dumps(sample))
        self.assertNotIn("private_tag",json.dumps(sample))
        self.assertFalse(list(self.dest.iterdir()))

    def test_preview_and_export_agree_with_identical_timestamps(self):
        with closing(sqlite3.connect(self.db / "message.sqlite")) as db, db:
            db.execute(f"CREATE TABLE {TABLE}(Message,CreateTime)")
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,1700000000)", [(str(i),) for i in range(12)])
        sid = self.cli("index")["sessions"][0]["id"]
        items = self.cli("preview", selection=[sid])["messages"]
        self.assertEqual([m["text"] for m in items], [str(i) for i in range(6, 12)])
        result = self.cli("export", "--formats","html",selection=[sid])
        path = Path(result["output"])
        all_rows = self.wx["integrity"].read_chunk(path, {"id":sid,"count":12}, 0, self.wx["naming"])
        self.assertEqual([m["text"] for m in items],[m["text"] for m in all_rows[-6:]])

    def test_ties_in_tables_with_shadowed_or_missing_rowid(self):
        with closing(sqlite3.connect(self.db / "message_1.sqlite")) as db, db:
            db.execute(f"CREATE TABLE {TABLE}(Message,CreateTime,_rowid_ TEXT, rowid TEXT)")
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,1700000000,?,?)",
                           [(str(i), str(12-i), "same") for i in range(12)])
        with closing(sqlite3.connect(self.db / "message_2.sqlite")) as db, db:
            db.execute(f"CREATE TABLE {TABLE}(Message,CreateTime,num INTEGER PRIMARY KEY) WITHOUT ROWID")
            db.executemany(f"INSERT INTO {TABLE} VALUES(?,1700000000,?)",[(str(i),i) for i in range(12,15)])
        sid = self.cli("index")["sessions"][0]["id"]
        items = self.cli("preview", selection=[sid])["messages"]
        result = self.cli("export", "--formats","html",selection=[sid])
        path = Path(result["output"])
        rows = self.wx["integrity"].read_chunk(path, {"id":sid,"count":15},0,self.wx["naming"])
        self.assertEqual([r["text"] for r in rows],[str(i) for i in range(15)])
        self.assertEqual([m["text"] for m in items], [str(i) for i in range(9,15)])

    def test_new_wal_and_database_are_not_silent(self):
        self.shard("message.sqlite", [("body", 1700000000, 1)])
        token = self.cli("index")["sourceToken"]
        extra = self.db / "message.sqlite-wal"
        extra.touch()
        self.cli("export", "--all", "--source-token", token, ok=False)
        extra.unlink()
        self.shard("message2.sqlite", [("new", 1700000001, 2)])
        self.cli("export", "--all", "--source-token", token, ok=False)
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_missing_tail_in_a_database_log_is_not_a_clean_export(self):
        live = self.root / "live.sqlite"
        with closing(sqlite3.connect(live)) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
            db.execute(f"CREATE TABLE {TABLE}(Message, CreateTime)")
            db.execute(f"INSERT INTO {TABLE} VALUES('base', 1)")
            db.commit()
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            db.execute(f"INSERT INTO {TABLE} VALUES('second', 2)")
            db.commit()
            db.execute(f"INSERT INTO {TABLE} VALUES('third', 3)")
            db.commit()
            main = live.read_bytes()
            log = (self.root / "live.sqlite-wal").read_bytes()
        (self.db / "message.sqlite").write_bytes(main)
        wal = self.db / "message.sqlite-wal"
        for name, data, count, gap in (
            ("empty", b"", 1, 0), ("intact", log, 3, 0),
            ("short header", log[:10], 1, 1), ("bad header", bytes(32)+log[32:], 1, 1),
            ("incomplete page", log[:-1], 2, 1),
            ("damaged last page", log[:-1]+bytes([log[-1] ^ 1]), 2, 1),
        ):
            with self.subTest(case=name):
                wal.write_bytes(data)
                listing = self.cli("index")
                self.assertEqual(listing["sessions"][0]["count"], count)
                self.assertEqual(listing["sourceIssues"]["wal"], gap)
                self.assertEqual(bool(listing["sourceWarning"]), bool(gap))
                self.assertEqual(wal.read_bytes(), data)
                self.assertEqual((self.db / "message.sqlite").read_bytes(), main)
                self.assertFalse((self.db / "message.sqlite-shm").exists())
        export = self.cli("export", "--all", "--formats", "html,txt")
        self.assertEqual(export["messages"], 2)
        for response in (export, self.cli("diagnose", "--all"),
                         self.cli("verify", "--folder", export["output"])):
            self.assertEqual(response["sourceIssues"]["wal"], 1)
            self.assertIn("WAL", response["sourceWarning"])

    def test_manifest_wal_and_reused_log_space(self):
        device = self.root / "device"
        device.mkdir()
        self.shard("message.sqlite", [("synthetic", 1, 1)])
        fid = "a"*40
        shutil.copyfile(self.db/"message.sqlite", device/fid)
        with closing(sqlite3.connect(device/"Manifest.db")) as manifest:
            manifest.execute("PRAGMA journal_mode=WAL")
            manifest.execute("CREATE TABLE Files(fileID, relativePath, domain)")
            manifest.execute("INSERT INTO Files VALUES(?, 'Documents/test/DB/message.sqlite', 'AppDomain-com.tencent.xin')", (fid,))
            manifest.commit()
        wal = device/"Manifest.db-wal"
        wal.write_bytes(b"short")
        # macOS SQLite may leave sidecars after closing the fixture writer.
        def snapshot():
            return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in device.iterdir()}
        before = snapshot()
        listing = self.cli("index", "--source", device)
        self.assertEqual(listing["sourceIssues"]["wal"], 1)
        self.assertEqual(snapshot(), before)

        with closing(sqlite3.connect(self.db/"message.sqlite")) as db:
            db.execute("PRAGMA journal_mode=WAL")
            for i in range(4):
                db.execute(f"INSERT INTO {TABLE} VALUES('test', ?, ?, 1, 0)", (i+2,i+2))
                db.commit()
            db.execute("PRAGMA wal_checkpoint(RESTART)").fetchall()
            db.execute(f"INSERT INTO {TABLE} VALUES('current', 6, 6, 1, 0)")
            db.commit()
            clean = self.cli("index")
            self.assertEqual(clean["sessions"][0]["count"], 6)
            self.assertEqual(clean["sourceIssues"]["wal"], 0)

    def test_archive_is_not_a_backup_and_missing_disk_can_recover(self):
        self.shard("message.sqlite", [("text", 1700000000, 1)])
        index = self.cli("index")
        token = index["sourceToken"]
        sid = index["sessions"][0]["id"]
        result = self.cli("export", "--source-token", token, selection=[sid])
        archive = Path(result["output"])
        self.assertEqual(self.cli("backups","--source",archive)["issue"],"archive")
        invalid = self.cli("export", "--source-token", token, "--output", archive, selection=[sid], ok=False)
        self.assertNotIn("sourceChanged", invalid)
        (archive/"未完成.partial").touch()
        self.assertEqual(self.cli("backups","--source",archive)["issue"],"partialArchive")
        self.db.rename(self.root/"offline")
        for action in ("preview","diagnose","export"):
            problem = self.cli(action, "--source-token", token, selection=[sid], ok=False)
            self.assertTrue(problem["sourceChanged"])
            self.assertNotIn("Manifest.db", problem["error"])

    def test_finder_status_and_ambiguous_sources(self):
        # The picker must not silently prefer a loose DB over a device backup.
        folder = self.db / "device"
        folder.mkdir()
        with closing(sqlite3.connect(folder / "Manifest.db")) as db, db:
            db.execute("CREATE TABLE Files(fileID TEXT, relativePath TEXT, domain TEXT)")
        (folder / "Status.plist").write_bytes(plistlib.dumps({"SnapshotState": "pending"}))
        self.shard("message.sqlite", [("body", 1700000000, 1)])
        choices = self.cli("backups")["items"]
        self.assertEqual({item["folder"] for item in choices}, {"device", ""})
        self.assertTrue(next(i for i in choices if not i["raw"])["unfinished"])
        self.assertIn("备份尚未完成", self.cli("index", "--source", folder, ok=False)["error"])
        (folder / "Status.plist").write_bytes(plistlib.dumps({"SnapshotState": "finished"}))
        (folder / "Manifest.plist").write_bytes(b"<?xml version='1.0'?><plist>")
        failure = self.cli("index", "--source", folder, ok=False)["error"]
        self.assertNotIn("ExpatError", failure)
        (folder / "Manifest.plist").write_bytes(plistlib.dumps(
            {"IsEncrypted": True, "Data": b"0" * (16 * 1024**2)}, fmt=plistlib.FMT_BINARY))
        device, = self.cli("backups", "--source", folder)["items"]
        self.assertTrue(device["encrypted"])
        self.assertIn("加密", self.cli("index", "--source", folder, ok=False)["error"])

    def test_read_only_jobs_can_be_stopped_without_creating_output(self):
        self.shard("message.sqlite", [("text", 1700000000, 1)])
        session, = self.cli("index")["sessions"]
        for action, args in [("index", []), ("diagnose", []), ("verify", ["--folder", self.dest])]:
            command = [sys.executable, "-I", "-B", PROGRAM, action, "--source", self.db, "--cancel-on-eof", *args]
            payload = json.dumps([session["id"]]) + "\n" if action == "diagnose" else ""
            run = subprocess.run(command, capture_output=True, text=True, input=payload, cwd=self.root, timeout=15)
            self.assertEqual(run.returncode, 0, action)
            self.assertEqual(json.loads(run.stdout), {"cancelled": True})
        self.assertFalse(list(self.dest.iterdir()))

    def test_conflicting_database_locations_and_linked_wal_are_reported(self):
        source = self.root / "device"
        source.mkdir()
        with closing(sqlite3.connect(source / "Manifest.db")) as manifest, manifest:
            manifest.execute("CREATE TABLE Files(fileID TEXT,relativePath TEXT,domain TEXT)")
            for index, name in enumerate(("MM.sqlite", "message.sqlite", "message.sqlite")):
                fid = str(index) * 40
                manifest.execute("INSERT INTO Files VALUES(?,?,'AppDomain-com.tencent.xin')",
                                 (fid, "Documents/fixture/DB/"+name))
                with closing(sqlite3.connect(source / fid)) as db, db:
                    db.execute(f"CREATE TABLE {TABLE}(Message,CreateTime)")
                    db.execute(f"INSERT INTO {TABLE} VALUES('synthetic',1700000000)")
        (source / "Manifest.db-wal").symlink_to(self.root / "absent")
        listing = self.cli("index", "--source", source)
        self.assertEqual(listing["sourceIssues"], {"databases":1,"tables":0,"wal":1})
        self.assertEqual(listing["sessions"][0]["count"],1)
        self.assertTrue(listing["sourceWarning"])

    def test_stopped_maintenance_keeps_only_published_copies(self):
        self.shard("message.sqlite", [("text", 1700000000, 1)])
        original = Path(self.cli("export", "--formats","html,txt","--all")["output"])
        before = set(self.dest.iterdir())
        command = [str(PROGRAM), "enhance", "--avatars", "--folder", str(original),
                   "--source", str(self.db), "--cancel-on-eof"]
        read, write = os.pipe()
        with os.fdopen(read) as stream, os.fdopen(write, "w") as sender:
            def stop(line):
                if line.startswith("正在生成本地归档校验值"):
                    sender.close()
            with patch.object(sys, "argv", command), patch.object(sys, "stdin", stream), \
                    patch.dict(self.wx["run"].__globals__, log=stop):
                cancelled = self.wx["run"]()
        self.assertTrue(cancelled["cancelled"])
        self.assertEqual(cancelled["outputs"], [])
        self.assertEqual(before,set(self.dest.iterdir()))
        self.assertEqual(self.cli("verify","--folder",original)["mode"],"checksum")

    def test_stop_batch_rename_at_safe_boundary(self):
        self.shard("message.sqlite", [("text", 1700000000, 1)])
        original = Path(self.cli("export", "--formats","html","--all","--layout","classic")["output"])
        a,b = (self.dest/f"WeChat-20231005-142200-0000000{i}" for i in [1,2])
        shutil.copytree(original,a)
        shutil.copytree(original,b)
        read, write = os.pipe()
        rename = self.wx["naming"].rename_legacy
        command = [str(PROGRAM), "rename", "--folder", str(a), "--folder", str(b), "--cancel-on-eof"]
        with os.fdopen(read) as stream, os.fdopen(write, "w") as sender:
            def stop(*args, **kwargs):
                result = rename(*args, **kwargs)
                sender.close()
                return result
            with patch.object(sys, "argv", command), patch.object(sys, "stdin", stream), \
                    patch.object(self.wx["naming"], "rename_legacy", stop), redirect_stderr(StringIO()):
                cancelled = self.wx["run"]()
        self.assertTrue(cancelled["cancelled"])
        renamed, = cancelled["outputs"]
        self.assertFalse(a.exists())
        self.assertTrue(b.is_dir())
        for folder in (renamed,b,original):
            self.assertEqual(self.cli("verify","--folder",folder)["mode"],"checksum")


if __name__ == "__main__":
    unittest.main(verbosity=2)
