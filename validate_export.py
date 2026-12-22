"""Offline, synthetic-only integration tests. Python 3.9+, no packages required.

    python3 -I -B validate_export.py /path/to/wechat_txt.py
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import sqlite3
import subprocess
import sys
import tempfile


DOMAIN = "AppDomain-com.tencent.xin"
ACCOUNT_A, ACCOUNT_B = "a" * 32, "b" * 32
PEER = "wxid_synthetic_friend"
OTHER = "wxid_synthetic_another"
START = 1717000000
NAME = "同名好友"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def protobuf_remark(nick, alias, remark):
    result = bytearray()
    for n, field in enumerate((nick, alias, remark), 1):
        value = field.encode("utf-8")
        check(len(value) < 128, "fixture only supports short values")
        result.extend(bytes([n * 8 + 2, len(value)]) + value)
    return bytes(result)


def build_backup(root, encrypted=False):
    root.mkdir()
    for filename, attrs in [
        ("Manifest.plist", {"IsEncrypted": encrypted, "Version": "9.1"}),
        ("Status.plist", {"SnapshotState": "finished", "IsFullBackup": True}),
        ("Info.plist", {"Device Name": "Synthetic iPhone", "Product Version": "26.0"}),
    ]:
        (root / filename).write_bytes(plistlib.dumps(attrs))
    manifest = sqlite3.connect(str(root / "Manifest.db"))
    manifest.execute("CREATE TABLE Files (fileID TEXT PRIMARY KEY, domain TEXT,"
                     " relativePath TEXT, flags INTEGER, file BLOB)")

    def open_db(account, name):
        path = "Documents/{}/DB/{}".format(account, name)
        fid = hashlib.sha1((DOMAIN + "-" + path).encode()).hexdigest()
        target = root / fid[:2] / fid
        target.parent.mkdir(exist_ok=True)
        manifest.execute("INSERT INTO Files VALUES (?, ?, ?, 1, NULL)", (fid, DOMAIN, path))
        return sqlite3.connect(str(target))

    def contacts(account, users):
        db = open_db(account, "WCDB_Contact.sqlite")
        db.execute("CREATE TABLE Friend (userName TEXT, dbContactRemark BLOB)")
        for user, nick, alias, remark in users:
            db.execute("INSERT INTO Friend VALUES (?, ?)",
                       (user, protobuf_remark(nick, alias, remark)))
        db.commit()
        db.close()

    def messages(account, name, groups):
        db = open_db(account, name)
        for user, rows in groups:
            table = "Chat_" + hashlib.md5(user.encode()).hexdigest()
            db.execute("CREATE TABLE " + table + " (CreateTime INTEGER, Des INTEGER,"
                       " MesLocalID INTEGER PRIMARY KEY AUTOINCREMENT, MesSvrID INTEGER,"
                       " Type INTEGER, Message TEXT, Status INTEGER DEFAULT 0,"
                       " ImgStatus INTEGER DEFAULT 0, TableVer INTEGER DEFAULT 1)")
            for offset, des, kind, value, server in rows:
                db.execute("INSERT INTO " + table + " (CreateTime,Des,Type,Message,MesSvrID)"
                           " VALUES (?, ?, ?, ?, ?)", (START + offset, des, kind, value, server))
        db.commit()
        db.close()

    # The same peer and remark on two accounts must produce separate session IDs.
    contacts(ACCOUNT_A, [(PEER, "昵称甲", "alias_a", NAME),
                         (OTHER, "昵称乙", "alias_other", "另一个朋友")])
    contacts(ACCOUNT_B, [(PEER, "昵称丙", "alias_b", NAME)])
    # Local IDs repeat across shards. Insertion order differs from chronological order.
    messages(ACCOUNT_A, "MM.sqlite", [
        (PEER, [(40, 0, 1, "A_LATE_你好🌍", 1004),
                (10, 1, 1, "A_FIRST", 1001),
                (25, 1, 1, "A_TWIN", 0)]),
        (OTHER, [(22, 1, 1, "OTHER_PRIVATE", 1007)])])
    messages(ACCOUNT_A, "message_1.sqlite", [
        (PEER, [(20, 0, 1, "A_SECOND", 1002),
                (30, 1, 3, "<msg><img/></msg>", 1003),
                (25, 1, 1, "A_TWIN", 0),
                (50, 1, 1, b"\x28\xb5\x2f\xfd\xff\xfe", 1005),
                (60, 1, 1, "A_AFTER_BAD", 1006)])])
    messages(ACCOUNT_B, "message_1.sqlite", [
        (PEER, [(10, 1, 1, "B_PRIVATE", 1001)])])
    manifest.commit()
    manifest.close()


def fingerprint(root):
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns,
            hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None)
            for p in root.rglob("*")}


def run_tests(program, tmp):
    source = tmp / "Finder 备份"
    locked = tmp / "加密备份"
    output = tmp / "本地导出"
    output.mkdir()
    build_backup(source)
    build_backup(locked, encrypted=True)
    original = [fingerprint(source), fingerprint(locked)]
    env = dict(os.environ, HOME=str(tmp), TMPDIR=str(tmp), PYTHONNOUSERSITE="1")

    def call(action, root, ids=None, fail=False):
        command = [sys.executable, "-I", "-B", str(program), action, "--source", str(root)]
        if action == "export":
            command.extend(["--output", str(output)])
        result = subprocess.run(command, input=json.dumps(ids).encode() if ids is not None else b"",
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45,
                                env=env, cwd=str(tmp))
        try:
            data = json.loads(result.stdout.decode("utf-8"))
        except (ValueError, UnicodeError):
            raise AssertionError("Expected one UTF-8 JSON object, got {!r} stderr {!r}".format(
                result.stdout[:400], result.stderr[:400])) from None
        check(isinstance(data, dict), "Expected a JSON object")
        if fail:
            check(result.returncode != 0 and isinstance(data.get("error"), str) and data["error"],
                  "Encrypted backup must fail with a JSON error")
        else:
            check(result.returncode == 0, "Command failed: {!r} {!r}".format(data, result.stderr[:400]))
            check(isinstance(data.get("warnings"), list), "Missing warnings list")
        return data

    def export(ids, n, rows):
        info = call("export", source, ids)
        check(info.get("chats") == n and info.get("messages") == rows, "Wrong counts: " + str(info))
        check(info.get("unreadable") == 1, "One corrupt text must be reported separately from media")
        folder = Path(info["output"]).resolve()
        check(folder.is_dir() and output.resolve() in folder.parents, "Expected a new output folder")
        docs = [path.read_text(encoding="utf-8-sig") for path in folder.rglob("*")
                if path.is_file() and path.suffix.lower() == ".txt"]
        check(docs, "Missing TXT output")
        return folder, docs

    try:
        sessions = call("index", source)["sessions"]
        check(len(sessions) == 3, "Expected three sessions after combining shards")
        required = {"id", "name", "account", "user", "aliases", "kind", "count", "latest"}
        check(all(required <= set(s) and isinstance(s["id"], str) and s["id"] for s in sessions),
              "Incomplete session metadata")
        ids = [s["id"] for s in sessions]
        check(len(set(ids)) == 3, "Duplicate session IDs across accounts")
        check({s["id"] for s in call("index", source)["sessions"]} == set(ids), "Unstable IDs")
        same_name = [s for s in sessions if s["name"] == NAME]
        check(len(same_name) == 2 and len({s["account"] for s in same_name}) == 2,
              "Distinct accounts with same contact should remain distinct")
        check(all(s["user"] == PEER for s in same_name), "Wrong contact mapping")
        target = next(s for s in same_name if s["count"] == 8)
        check(sorted(s["count"] for s in sessions) == [1, 1, 8], "Index counts are wrong")
        check("昵称甲" in str(target["aliases"]) and "alias_a" in str(target["aliases"]),
              "Missing nickname or alias in contact index")
        print("PASS index, contact fields, account isolation, cross-shard counts")
        first, docs = export([target["id"]], 1, 8)
        joined = "\n".join(docs)
        check("OTHER_PRIVATE" not in joined and "B_PRIVATE" not in joined,
              "Unselected chat leaked into selected output")
        chat = next(doc for doc in docs if "A_FIRST" in doc)
        markers = ["A_FIRST", "A_SECOND", "A_TWIN", "A_LATE_你好🌍", "A_AFTER_BAD"]
        check(all(x in chat for x in markers) and chat.count("A_TWIN") == 2,
              "Lost same-second messages or interrupted after corrupt frame")
        positions = [chat.index(x) for x in markers]
        check(positions == sorted(positions), "Messages out of order")
        check(re.search(r"图片|图像|照片|image|photo|非文本|类型\s*[:：]?\s*3",
                        chat[positions[2]:positions[3]], re.I), "Missing image placeholder")
        check(re.search(r"失败|无法|不可|未能|异常|损坏|压缩|解码|未解析|unreadable|invalid|corrupt|decode",
                        chat[positions[3]:positions[4]], re.I), "Missing corrupt message placeholder")
        first_prefix = chat[:positions[0]].rstrip().splitlines()[-1]
        second_prefix = chat[positions[0]:positions[1]].rstrip().splitlines()[-1]
        check(re.search("同名好友|对方|昵称甲|wxid_synthetic_friend|收到|对面|received|friend", first_prefix, re.I)
              and re.search(r"我|自己|本人|发出|发送|\bme\b|\bself\b|sent", second_prefix, re.I),
              "Check Des=1 incoming and Des=0 outgoing sender labels")
        print("PASS selected TXT, chronological merge, sender direction, placeholders, UTF-8")
        first_snapshot = fingerprint(first)
        second, docs = export(ids, 3, 10)
        check(first != second and fingerprint(first) == first_snapshot, "Prior export overwritten")
        for marker in ("A_FIRST", "OTHER_PRIVATE", "B_PRIVATE"):
            check(sum(marker in doc for doc in docs) == 1, "Missing/duplicate chat: " + marker)
        check(not any("A_FIRST" in d and "B_PRIVATE" in d for d in docs),
              "Two accounts merged into a single chat")
        print("PASS all selected, no name collisions, fresh output directory")
        call("index", locked, fail=True)
        call("export", locked, ids, fail=True)
        print("PASS encrypted backup refused")
    finally:
        check(original == [fingerprint(source), fingerprint(locked)], "Original backup modified")
    print("PASS input files unchanged")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("script", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wechat_synthetic_") as directory:
        run_tests(args.script.resolve(strict=True), Path(directory))
