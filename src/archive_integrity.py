"""Local v2 archive validation. Never evaluate archive code or follow paths from a checksum file."""
import hashlib
import json
import os
import re
import stat
import unicodedata


MANIFEST = "WeChatExport.json"
MAX_CHUNK = 128 * 1024**2
MARKER = "未完成.partial"
MEDIA_TYPES = {"image", "audio", "video", "file", "sticker"}
INDEX_COUNTS = ("sourceIssues", "unreadable", "missing")

class CheckFailed(ValueError):
    """Only fixed, path-free messages from this class may be shown directly."""


def txt_files(path):
    # AppleDouble files may be added when a Mac archive is moved to another
    # filesystem. As in _digest, these are not exported transcripts.
    return (file for file in path.glob("*.txt") if not file.name.startswith("._") and file.is_file())


def archive_path(value, api):
    try:
        return api["naming"]._archive_path(value)
    except FileNotFoundError:
        raise CheckFailed("找不到所选归档。请确认磁盘已连接，重新选择完整文件夹。") from None
    except ValueError:
        raise CheckFailed("请直接选择归档所在的实际文件夹，不要通过符号链接打开。") from None


def batch_problems(failures):
    """Identify failed selections by their original order without exposing paths."""
    if not failures:
        return ""
    first = sorted(failures)[:3]
    text = "\n".join(f"第 {i} 份未处理。{reason}" for i, reason in first)
    if len(failures) > len(first):
        text += f"\n另有 {len(failures) - len(first)} 份未处理。请分批尝试。"
    return text


def source_warning(issues):
    if issues is None:
        return "这份导出未记录备份的读取情况。"
    labels = (("databases", "个聊天数据库未读取"), ("tables", "张聊天表已跳过"),
              ("wal", "份数据库日志（WAL）未完整读入，可能缺少最近的消息"))
    parts = [f"{issues[k]} {label}" for k, label in labels if issues[k]]
    return "来源可能不完整，" + "、".join(parts) + "。" if parts else ""


class SourceDigest:
    """A salted digest of one conversation, without adding raw sender IDs or per-row hashes."""
    def __init__(self, salt, sid):
        if not isinstance(salt, str) or not re.fullmatch("[0-9a-f]{32}", salt):
            raise ValueError("无效来源标记。")
        self._hash = hashlib.sha256(bytes.fromhex(salt) + sid.encode("ascii"))

    def add(self, stamp, local, body, kind, direction, sender):
        payload = body if isinstance(body, bytes) else str(body).encode("utf-8")
        header = (stamp, local, kind, direction, sender, type(body).__name__, len(payload))
        self._hash.update(repr(header).encode("utf-8") + b"\n")
        self._hash.update(payload)

    def value(self):
        return self._hash.hexdigest()


def _json(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(path, summary, naming, log, sealing=False, check_stop=None):
    """Bind metadata and relative filenames, lengths and bytes into one fixed-size checksum."""
    digest = hashlib.sha256(_json(summary) + b"\n")
    layout = naming.layout_for(path)
    manifest = layout.manifest
    count = 0
    total_bytes = 0
    next_report = 128 * 1024**2

    def visit(fd, prefix):
        nonlocal count, total_bytes, next_report
        for name in sorted(os.listdir(fd), key=lambda s: unicodedata.normalize("NFC", s)):
            entry = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(entry.st_mode):
                with naming._dir(name, fd) as child:
                    if layout.batch and not prefix and name != layout.data:
                        # v2 binds each child name and exact v1 manifest. Each
                        # child is itself fully checked by inspect_archive, so
                        # large videos are read only once per seal or verify.
                        label = unicodedata.normalize("NFC", name)
                        if not naming.valid_child(label):
                            raise ValueError("聊天文件夹名称不符。")
                        with naming._dir(naming.SINGLE.data, child) as data:
                            if naming._required(data, MANIFEST).st_size > 4096:
                                raise ValueError("无效校验清单。")
                            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                            with os.fdopen(os.open(MANIFEST, flags, dir_fd=data), "rb") as stream:
                                payload = stream.read(4097)
                        if not 0 < len(payload) <= 4096:
                            raise ValueError("无效校验清单。")
                        digest.update(_json(["chat", label, len(payload)]) + b"\n")
                        digest.update(payload)
                    else:
                        visit(child, prefix + name + "/")
                continue
            if not stat.S_ISREG(entry.st_mode):
                raise ValueError("不支持的归档文件。")
            if prefix + name == manifest or (not prefix and sealing and name == MARKER):
                continue
            if name.casefold().endswith(".partial"):
                raise ValueError("归档未完成。")
            if name == ".DS_Store" or name.startswith("._"):
                continue
            relative = unicodedata.normalize("NFC", prefix + name)
            digest.update(_json([relative, entry.st_size]) + b"\n")
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open(name, flags, dir_fd=fd), "rb") as stream:
                if not os.path.samestat(entry, os.fstat(stream.fileno())):
                    raise ValueError("归档已变化。")
                total = 0
                while True:
                    if check_stop:
                        check_stop()
                    block = stream.read(1024**2)
                    if not block:
                        break
                    total += len(block)
                    digest.update(block)
                    total_bytes += len(block)
                    if total_bytes >= next_report:
                        log(f"已核对 {total_bytes // 1024**2:,} MiB 归档文件")
                        next_report += 128 * 1024**2
                if total != entry.st_size or entry.st_mtime_ns != os.fstat(stream.fileno()).st_mtime_ns:
                    raise ValueError("文件已变化。")
            count += 1
            if count % 500 == 0:
                log(f"已核对 {count:,} 个文件")

    with naming._dir(path) as root:
        visit(root, "")
    return digest.hexdigest()


def seal(path, api, summary, *, announce=True):
    """The caller publishes the directory or removes its partial marker only after this succeeds."""
    api["guard"](path)
    if announce:
        api["log"]("正在生成本地归档校验值…")
    checksum = _digest(path, summary, api["naming"], api["log"], sealing=True,
                       check_stop=api["control"].check)
    content = _json(dict(summary, sha256=checksum)) + b"\n"
    api["guard"](path, len(content))
    layout = api["naming"].layout_for(path)
    parent = path/layout.data if layout.single or layout.batch else path
    with api["naming"]._dir(parent) as fd, os.fdopen(
            os.open(MANIFEST,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd),"wb") as output:
        output.write(content)
        output.flush()
        os.fsync(output.fileno())


def write_copy_index(out, index, summary, api):
    """Carry existing provenance forward. Never invent missing legacy statistics."""
    index["integrityVersion"] = 1
    for key in INDEX_COUNTS:
        if summary[key] is None:
            index.pop(key, None)
        else:
            index[key] = summary[key]
    layout = api["naming"].layout_for(out)
    api["emit_js"](out / layout.data / "index.js", "window.WXIndex=" + api["js_data"](index) + ";\n")


def _media(path, obj, sid, keys, sizes, layout):
    for key in keys:
        if key not in obj:
            continue
        relative = obj[key]
        if not isinstance(relative, str) or relative.count("/") != 2:
            raise ValueError("无效媒体路径。")
        group, area, leaf = relative.split("/")
        # Only explicit asset fields may point to a cover, original or avatar.
        if key == "src":
            kind = obj.get("k")
            if kind not in MEDIA_TYPES:
                raise ValueError("媒体类型不符。")
        else:
            kind = "avatar" if key == "selfAvatar" else key
        if layout.single:
            if kind == "avatar":
                valid = re.fullmatch(r"[0-9a-f]{32}\.(?:jpg|png|gif|webp)",leaf)
            else:
                valid = re.fullmatch(r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}-[0-9]{2}-[0-9]{2}|时间未知) · "
                                     r'[^/\\:*?"<>|#%\x00-\x1f\x7f]+\.[a-z0-9]{1,12}',leaf)
        else:
            valid = re.fullmatch(r"[\w.-]+",leaf,re.ASCII)
        if (not valid or (group,area)!=layout.area(sid,kind)
                or leaf in (".","..",".DS_Store") or leaf.startswith("._")):
            raise ValueError("媒体引用范围不符。")
        if relative not in sizes:
            try:
                info = (path / relative).lstat()
            except FileNotFoundError:
                raise CheckFailed("缺少网页引用的媒体文件。请从原归档复制整个文件夹，保留全部子目录。") from None
            if not stat.S_ISREG(info.st_mode) or not info.st_size:
                raise ValueError("媒体文件不可用。")
            sizes[relative] = info.st_size
        if key == "src" and "size" in obj and (type(obj["size"]) is not int or obj["size"] != sizes[relative]):
            raise ValueError("媒体文件长度不符。")


def read_chunk(path, chat, i, naming, media_filter=None):
    sid = chat["id"]
    layout = naming.layout_for(path)
    file = path / layout.data / sid / f"{i}.js"
    with os.fdopen(os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CHUNK:
            raise ValueError("数据分块过大或无效。")
        payload = stream.read(info.st_size + 1)
        if len(payload) != info.st_size:
            raise CheckFailed("读取期间归档发生变化。请等待文件复制完成后重试。")
    text = payload.decode("utf-8").strip()
    del payload
    prefix = 'window.WXChunk(' + json.dumps(sid) + ',' + str(i) + ','
    if not text.startswith(prefix) or not text.endswith(");"):
        raise ValueError("分块格式无法识别。")
    rows = json.loads(text[len(prefix):-2], object_pairs_hook=naming._unique, parse_constant=naming._invalid)
    if not isinstance(rows, list) or len(rows) != min(600, chat["count"] - 600 * i):
        raise ValueError("分块消息数量异常。")
    sizes = {}  # Bound the cache to one chunk, including repeated avatars and stickers.
    for m in rows:
        if (not isinstance(m, dict) or type(m.get("t")) is not int or type(m.get("me")) is not bool
                or not all(isinstance(m.get(k), str) for k in ("text", "k", "who"))):
            raise ValueError("消息格式无效。")
        if media_filter is not None and m["k"] not in media_filter:
            raise CheckFailed("网页中的消息与导出时选定的类型不符。请从原归档重新复制完整文件夹。")
        _media(path, m, sid, ("src", "raw", "poster", "avatar"), sizes, layout)
    return rows


def _read_summary(path, api):
    naming = api["naming"]
    layout = naming.layout_for(path)
    parent = path/layout.data if layout.single or layout.batch else path
    with naming._dir(parent) as fd, os.fdopen(os.open(
            MANIFEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,dir_fd=fd), "rb") as stream:
        data = stream.read(4097)
    if len(data) > 4096:
        raise ValueError("校验清单过大。")
    summary = json.loads(data, object_pairs_hook=naming._unique, parse_constant=naming._invalid)
    fields = {"version", "html", "txt", "chats", "messages", "unreadable", "missing", "sourceIssues", "sha256"}
    if (not isinstance(summary, dict) or set(summary) != fields
            or type(summary["version"]) is not int or summary["version"] != (2 if layout.batch else 1)):
        raise ValueError("未知校验清单版本。")
    checksum = summary.pop("sha256")
    issues = summary["sourceIssues"]
    if issues is not None and (not isinstance(issues, dict) or set(issues) != {"databases", "tables", "wal"}
                               or any(type(n) is not int or n < 0 for n in issues.values())):
        raise ValueError("来源统计无效。")
    if (type(summary["html"]) is not bool or type(summary["txt"]) is not bool
            or not (summary["html"] or summary["txt"])
            or any(type(summary[k]) is not int or summary[k] < 1 for k in ("chats", "messages"))
            or summary["messages"] < summary["chats"]
            or any(summary[k] is not None and (type(summary[k]) is not int or not 0 <= summary[k] <= summary["messages"])
                   for k in ("missing", "unreadable"))):
        raise ValueError("归档统计无效。")
    if checksum != _digest(path, summary, naming, api["log"], check_stop=api["control"].check):
        raise CheckFailed("文件校验未通过。文件内容、名称或校验清单发生了变化。请保留原件，与其他副本核对。")
    return summary


def _check_provenance(index, summary):
    chats = index["chats"]
    has_digest = any("sourceDigest" in chat for chat in chats)
    if summary is None and (has_digest or any(k in index for k in ("integrityVersion", "sourceSalt", "mediaFilter"))):
        raise CheckFailed("缺少导出文件的校验清单。请从原保存位置重新复制整个文件夹。")
    if has_digest or "sourceSalt" in index or "mediaFilter" in index:
        if (not isinstance(index.get("sourceSalt"), str) or not re.fullmatch("[0-9a-f]{32}", index["sourceSalt"])
                or any(not isinstance(chat.get("sourceDigest"), str)
                       or not re.fullmatch("[0-9a-f]{64}", chat["sourceDigest"]) for chat in chats)):
            raise CheckFailed("归档的来源信息不完整。请从原归档重新复制整个文件夹。")
    if "mediaFilter" in index:
        kinds = index["mediaFilter"]
        if (not isinstance(kinds, list) or not kinds or any(not isinstance(k, str) or k not in MEDIA_TYPES for k in kinds)
                or kinds != sorted(set(kinds))):
            raise CheckFailed("归档记载的导出类型无效，无法安全核对消息范围。")
    if summary and any(k in index and _json(index[k]) != _json(summary[k]) for k in INDEX_COUNTS):
        raise CheckFailed("网页统计与校验清单不一致。请从原归档重新复制整个文件夹。")


def inspect_archive(path, api, require_web=True, *, child=False, children=None):
    """Check the whole tree first. Repairs and enhancements validate each chunk as they read it."""
    naming = api["naming"]
    if path.is_symlink() or not path.is_dir():
        raise CheckFailed("请选择实际的归档文件夹，不要选择文件夹链接。")
    if (path / MARKER).exists():
        raise CheckFailed("归档标记为未完成。请保留已有文件，检查空间后从备份重新导出。")
    layout = naming.layout_for(path)
    if child and not layout.single:
        raise CheckFailed("子文件夹应为单个聊天的完整导出。")
    if layout.batch and (os.path.lexists(path/naming.SINGLE.data) or os.path.lexists(path/naming.SINGLE.entry)):
        raise CheckFailed("汇总目录中含有冲突的单聊天文件。")
    if (layout.single or layout.batch) and ((path/layout.data).is_symlink() or (path/MANIFEST).exists() or (path/"index.html").exists()):
        raise CheckFailed("归档结构有冲突。请直接选择完整的导出文件夹。")
    has_manifest = (path / layout.manifest).exists()
    with naming._dir(path) as fd:
        if (layout.single or layout.batch) and not has_manifest:
            raise CheckFailed("缺少归档资料或校验清单，请从原归档重新复制整个文件夹。")
        if not has_manifest and not (path / layout.entry).is_file():
            raise CheckFailed("请选择完整的导出文件夹，包含随附的归档资料。单独的 TXT 文件无法核对。")
        if not child:
            naming._check_tree(fd, api["control"].check)
    try:
        summary = _read_summary(path, api) if has_manifest else None
    except CheckFailed:
        raise
    except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
        raise CheckFailed("无法识别导出文件的校验清单。请从原保存位置重新复制整个文件夹。") from None
    if layout.batch:
        return api["batch_archive"].inspect(path, summary, api, require_web, children)
    texts = sum(1 for _ in txt_files(path))
    if layout.single and summary["chats"] != 1:
        raise CheckFailed("单聊天归档的会话数量不符。")
    if summary and texts != (summary["chats"] if summary["txt"] else 0):
        raise CheckFailed("TXT 文件数量与校验清单不符。请从原归档重新复制整个文件夹。")
    if summary and not summary["html"]:
        if require_web:
            raise CheckFailed("这份归档只含 TXT。此功能需要离线网页，请选包含网页的完整导出文件夹。")
        return None, summary
    try:
        with naming._dir(path) as fd:
            naming._required(fd, layout.entry)
            with naming._dir(layout.data, fd) as data:
                index = naming._catalog(data, api["control"].check)
    except (ValueError, FileNotFoundError, NotADirectoryError):
        raise CheckFailed("网页入口或聊天数据不完整。请把整个导出文件夹一起复制。") from None
    if index.get("layout") != ("single" if layout.single else None):
        raise CheckFailed("网页目录与索引不匹配。")
    _check_provenance(index, summary)
    chats = index["chats"]
    count = sum(c["count"] for c in chats)
    for chat in chats:
        _media(path, chat, chat["id"], ("avatar", "selfAvatar"), {},layout)
    if summary is None:
        if require_web and texts and texts != len(chats):
            raise CheckFailed("随附的 TXT 文件与网页会话数量不一致。请检查是否复制了完整的原归档。")
        summary = dict(version=1, html=True, txt=bool(texts), sourceIssues=None,
                       unreadable=None, missing=None, chats=len(chats), messages=count)
    elif (type(index.get("integrityVersion")) is not int or index["integrityVersion"] != 1
          or (summary["chats"], summary["messages"]) != (len(chats), count)):
        raise ValueError("索引与校验清单不符。")
    return index, summary


def documents(path, api, require_web=True):
    """Return the overview and each validated, independently readable archive."""
    children = []
    index, summary = inspect_archive(path, api, require_web, children=children)
    return index, summary, children or [(path, index, summary)]


def check_chunks(parts, api):
    for path, index, _ in parts:
        if index:
            for chat in index["chats"]:
                for i in range(chat["chunks"]):
                    api["control"].check()
                    read_chunk(path, chat, i, api["naming"], index.get("mediaFilter"))


def verify(folders, api):
    problem = api["Problem"]
    if not folders or len(folders) != 1:
        raise problem("请选择一份归档文件夹。")
    try:
        path = archive_path(folders[0], api)
        manifest = path / api["naming"].layout_for(path).manifest
        checked = not manifest.parent.is_symlink() and manifest.is_file()
        _, summary, parts = documents(path, api, require_web=False)
        check_chunks(parts, api)
        if manifest.is_file() != checked or (path / MARKER).exists():
            raise CheckFailed("读取期间归档发生变化。请等待文件复制完成后重试。")
    except CheckFailed as exc:
        raise problem(str(exc)) from None
    except FileNotFoundError:
        raise problem("导出文件不全。请确认已复制整个文件夹，包括所有子文件夹。") from None
    except PermissionError:
        raise problem("没有读取归档的权限。请在访达中确认能打开归档文件夹，再重新选择它。") from None
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        raise problem("校验未通过。归档可能缺失、已变化、未完成或含符号链接。请保留原件并核对备份。") from None
    message = ("文件校验通过。" if checked else "文件结构可读取，但缺少导出时的校验清单，无法判断内容是否有改动。")
    message += f'共 {summary["chats"]:,} 个会话，{summary["messages"]:,} 条消息。'
    warning = source_warning(summary["sourceIssues"])
    if summary["unreadable"]:
        message += f'导出时有 {summary["unreadable"]:,} 条正文无法解码。'
    if summary["missing"]:
        message += f'导出时有 {summary["missing"]:,} 条媒体或附件未找到。'
    if checked:
        message += "校验只确认文件与生成清单时一致，不能证明备份包含所有聊天记录。"
    return dict(summary, mode="checksum" if checked else "structure", sourceWarning=warning,
                message=message + warning)
