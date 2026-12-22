"""Local names for WeChat archives. Importing this module performs no file I/O."""

import ctypes
import errno
import json
import os
import re
import stat
import sys
import unicodedata
from contextlib import contextmanager
from datetime import datetime
from itertools import count
from pathlib import Path

__all__ = ["make_folder", "FilenameReservations", "txt_name", "rename_legacy"]

# Leave room for the exporter's temporary ".<name>.partial" and for normalization
# on macOS filesystems. Budgets below apply to both NFC and NFD UTF-8 lengths.
_LIMIT = 190
_OLD = re.compile(r"WeChat-([0-9]{8}-[0-9]{6})-[a-z0-9_]{8}")
_SID = re.compile(r"[0-9a-f]{12}\.[0-9a-f]{32}")
_INDEX_LIMIT = 32 * 1024 * 1024
_DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])",re.I)


class Layout:
    """Fixed entry points shared by export, validation and maintenance."""
    def __init__(self, single, batch=False):
        self.single = single
        self.batch = batch
        self.entry = "01 打开聊天记录.html" if single else "index.html"
        self.data = "归档资料（请保留）" if single else "data"
        if batch:
            self.entry = "01 打开全部聊天记录.html"
            self.data = "汇总资料（请保留）"
        self.media = "聊天文件" if single else "media"
        self.manifest = (self.data + "/" if single or batch else "") + "WeChatExport.json"

    def area(self, sid, kind):
        if not self.single:
            return self.media, {"avatar":"avatars", "sticker":"stickers"}.get(kind,sid)
        if kind in ("avatar","poster"):
            return self.data, "头像" if kind=="avatar" else "视频封面"
        return self.media, {"audio":"语音","video":"视频","image":"图片","file":"附件",
                            "raw":"原始文件","sticker":"表情包"}[kind]

    def reader(self, template):
        raw = template.read_bytes()
        if self.single or self.batch:
            # Only the external script's relative URL differs. Do not alter
            # the inline script, its CSP hash, or use a redirect/second copy.
            old = b'<script src="data/index.js">'
            if raw.count(old)!=1:
                raise ValueError("找不到归档阅读器的数据入口。")
            raw = raw.replace(old, f'<script src="{self.data}/index.js">'.encode())
        return raw


CLASSIC = Layout(False)
SINGLE = Layout(True)
BATCH = Layout(False, batch=True)


def layout_for(path):
    if os.path.lexists(path/BATCH.data) or os.path.lexists(path/BATCH.entry):
        return BATCH
    if os.path.lexists(path/SINGLE.data) or os.path.lexists(path/SINGLE.entry):
        return SINGLE
    return CLASSIC


def _clean(value):
    value = unicodedata.normalize("NFC", str(value or ""))
    # Turn separators and non-printing controls into word boundaries.
    value = "".join(
        " " if ch in '/\\:*?"<>|' or unicodedata.category(ch) in ("Cf", "Cc", "Cs")
        else ch for ch in value
    )
    value = " ".join(value.split()).strip(" .")
    if re.fullmatch(r"(?:未匹配会话|未识别的聊天) [0-9a-fA-F]{10}", value):
        return value.rsplit(" ", 1)[0]
    if _DEVICE.fullmatch(unicodedata.normalize("NFKC",value).split(".",1)[0].rstrip()):
        return "聊天 "+value
    return value or "会话"


def _fit(value, budget):
    out = []
    for ch in value:
        cost = max(len(ch.encode()), len(unicodedata.normalize("NFD", ch).encode()))
        if cost > budget:
            break
        out.append(ch)
        budget -= cost
    return "".join(out).rstrip(" .") or "会话"


def _suffix(n):
    return "" if n == 1 else f"（{n}）"


def _folders(names, when):
    labels = [_clean(v) for v in names[:2]] or ["会话"]
    extra = f" 等 {len(names)} 个会话" if len(names) > 2 else ""
    tail = extra + when.strftime(" · %Y-%m-%d %H.%M")
    for n in count(1):
        ending = tail + _suffix(n)
        room = (_LIMIT - len(ending.encode()) - 3 * (len(labels) - 1)) // len(labels)
        yield "、".join(_fit(v, room) for v in labels) + ending


def _single_folders(name, kind, when):
    label = {"group":"微信群聊","person":"微信单聊","official":"微信公众号"}.get(kind,"微信聊天")
    tail = when.strftime(f" · {label} · %Y-%m-%d %H-%M 导出")
    for n in count(1):
        ending = tail + _suffix(n)
        yield _fit(_clean(name),_LIMIT-len(ending.encode())) + ending


def make_batch(base, size, when):
    label = when.strftime(f"微信聊天记录 · {size} 个聊天 · %Y-%m-%d %H-%M 导出")
    for n in count(1):
        path = base / (label + _suffix(n))
        try:
            path.mkdir(mode=0o700)
            return path
        except FileExistsError:
            continue


def valid_child(name):
    return (isinstance(name, str) and name == _clean(name) and not re.search(r"[#%]", name)
            and bool(re.fullmatch(r".+ · (?:群聊|单聊|公众号|聊天)(?:（[0-9]+）)?", name)))


def _folder_text(label):
    return _clean(label).replace("%","％").replace("#","＃")


def account_hints(rows):
    """Only disambiguate names shared by different accounts. No hash suffixes."""
    groups = {}
    for row in rows:
        key = (unicodedata.normalize("NFKC", _folder_text(row["name"])).casefold(), row["kind"])
        groups.setdefault(key, []).append(row)
    hints = {}
    for group in groups.values():
        if len({r["id"].split(".")[0] for r in group}) < 2:
            continue
        for row in group:
            suffix = " · " + row["id"][:6]
            raw = row["account"]
            if not raw.endswith(suffix):
                continue
            label = raw[:-len(suffix)].strip()
            if not label or label.startswith("wxid_"):
                continue
            generated = re.fullmatch(r"账户 ([1-9][0-9]*)", label)
            hints[row["id"]] = ("账号 "+generated[1] if generated else
                                "账号「"+_fit(_folder_text(label), 36)+"」")
    return hints


def make_child(base, row, used, account=""):
    # Each name is one literal path component in Finder and a relative file URL.
    # Reserve compatibility/case variants even on a case-sensitive source disk.
    name = _folder_text(row["name"])
    kind = {"group":"群聊", "person":"单聊", "official":"公众号"}.get(row["kind"], "聊天")
    if account:
        kind = account + " · " + kind
    stem = (unicodedata.normalize("NFKC", name).casefold(), kind)
    for n in count(used.next_number.get(stem, 1)):
        tail = " · " + kind + _suffix(n)
        label = _fit(name, 136-len(tail.encode())) + tail
        key = unicodedata.normalize("NFKC", label).casefold()
        if key in used:
            continue
        if not valid_child(label):
            raise ValueError("无法生成安全的聊天文件夹名。")
        with _dir(base) as fd:
            try:
                os.mkdir(label, mode=0o700, dir_fd=fd)
            except FileExistsError:
                continue
        used.add(key)
        used.next_number[stem] = n + 1
        return base / label


def single_transcript(name, webpage):
    label = _clean(name)
    if label.casefold().endswith(".txt"):
        label = label[:-4].rstrip(" .") or "会话"
    prefix = "02 " if webpage else ""
    tail = " · 文字记录.txt"
    return prefix + _fit(label,_LIMIT-len((prefix+tail).encode())) + tail


def media_stem(stamp, ordinal, kind, *, title="", duration=0, thumb=False):
    """The ordinal is the original message order, not a local ID. Stable
    disambiguation even for simultaneous messages, duplicate or long titles."""
    try:
        time = datetime.fromtimestamp(stamp).strftime("%Y-%m-%d %H-%M-%S") if stamp > 0 else "时间未知"
    except (ValueError,TypeError,OverflowError,OSError):
        time = "时间未知"
    serial = f"{ordinal:06d}"
    if kind == "file":
        # Prefix prevents a device name or dotfile. Keep the original stem
        # searchable, but only the exporter decides the real file extension.
        base = _clean(title).replace("%","％").replace("#","＃")
        return f"{time} · {serial} · " + _fit(base,120)
    label = {"audio":"语音","video":"视频","image":"图片","sticker":"表情包","poster":"视频封面"}[kind]
    if thumb:
        label += "（缩略图）"
    if kind in ("audio","video") and duration and 0 < duration <= 86400:
        label += f" {max(1,int(duration+0.5))}秒"
    return f"{time} · {label} · {serial}"


def make_folder(base: Path, names: list[str], when: datetime = None, *, single_kind=None) -> Path:
    """Create a private, new child of an existing output directory."""
    when = when or datetime.now()
    candidates = _single_folders(names[0],single_kind,when) if single_kind else _folders(names,when)
    for name in candidates:
        out = Path(base) / name
        try:
            out.mkdir(mode=0o700)
        except FileExistsError:
            continue
        return out


class FilenameReservations(set):
    """Append-only reservations for one export, including repeated unnamed chats."""
    def __init__(self):
        super().__init__()
        self.next_number = {}


def txt_name(name: str, used: set) -> str:
    """Reserve an output filename. Pass the same initially empty set per export."""
    stem = _clean(name)
    if stem.casefold().endswith(".txt"):
        stem = stem[:-4].rstrip(" .") or "会话"
    counters = used.next_number if isinstance(used, FilenameReservations) else None
    # The hint never bypasses the normalized collision check. Keep plain sets
    # working for callers that do not need the repeated-name optimization.
    for n in count(counters.get(stem, 1) if counters is not None else 1):
        ending = _suffix(n) + ".txt"
        candidate = _fit(stem, _LIMIT - len(ending.encode())) + ending
        key = unicodedata.normalize("NFKC", candidate).casefold()
        if key not in used:
            used.add(key)
            if counters is not None:
                counters[stem] = n + 1
            return candidate


@contextmanager
def _dir(name, parent=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def _check_tree(fd, check_stop=None):
    # Do not open, decode, or copy message content or external media.
    with os.scandir(fd) as items:
        for item in items:
            if check_stop:
                check_stop()
            if item.name.casefold().endswith(".partial"):
                raise ValueError("归档尚未完成，不能重命名。")
            if item.is_symlink():
                raise ValueError("归档含符号链接，不能重命名。")
            if item.is_dir(follow_symlinks=False):
                with _dir(item.name, fd) as child:
                    _check_tree(child, check_stop)
            elif not item.is_file(follow_symlinks=False):
                raise ValueError("归档包含非常规文件，不能重命名。")


def _required(fd, name):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
        raise ValueError("归档不完整，缺少有效网页或数据文件。")
    return info


def _invalid(*_):
    raise ValueError("会话索引格式不正确，未更改目录。")


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        _invalid()
    return result


def _catalog(data_fd, check_stop=None, *, batch=False):
    if _required(data_fd, "index.js").st_size > _INDEX_LIMIT:
        raise ValueError("会话索引过大，无法安全读取。")
    fd = os.open("index.js", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=data_fd)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            _invalid()
        raw = stream.read(_INDEX_LIMIT + 1)
    if len(raw) > _INDEX_LIMIT:
        _invalid()
    # The v2 writer always emits one assignment. Never execute a JS file.
    try:
        script = raw.decode("utf-8").strip()
        match = re.fullmatch(r"window\.WXIndex\s*=\s*(\{.*\})\s*;", script, re.S)
        if not match:
            _invalid()
        doc = json.loads(match[1], object_pairs_hook=_unique, parse_constant=_invalid)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        _invalid()
    chats = doc.get("chats")
    if type(doc.get("version")) is not int or doc["version"] != 2 or not isinstance(chats, list) or not chats:
        _invalid()
    seen = set()
    for chat in chats:
        if not isinstance(chat, dict):
            _invalid()
        sid, name = chat.get("id"), chat.get("name")
        size, chunks = chat.get("count"), chat.get("chunks")
        if not isinstance(sid, str) or not _SID.fullmatch(sid) or sid in seen:
            _invalid()
        if not isinstance(name, str) or type(size) is not int or size <= 0:
            _invalid()
        if type(chunks) is not int or chunks != (size + 599) // 600:
            _invalid()
        if batch:
            # The owning child is enumerated and checked independently. No path
            # from this JS index is passed to the filesystem.
            if not valid_child(chat.get("folder")):
                _invalid()
            seen.add(sid)
            continue
        with _dir(sid, data_fd) as folder:
            # Also reject surplus chunks from a partial copy or merged folders.
            # Finder's ._ sidecars do not represent message chunks.
            filenames = os.listdir(folder)
            if sum(bool(re.fullmatch(r"[0-9]+\.js", n)) for n in filenames) != chunks:
                _invalid()
            for i in range(chunks):
                if check_stop:
                    check_stop()
                _required(folder, f"{i}.js")
        seen.add(sid)
    if any(_SID.fullmatch(name) and (batch or name not in seen) for name in os.listdir(data_fd)):
        _invalid()
    return doc


def _rename_exclusive(src, dst):
    libc = ctypes.CDLL(None, use_errno=True)
    path_type, flags = ctypes.c_char_p, ctypes.c_uint
    old, new = os.fsencode(src), os.fsencode(dst)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        rename = libc.renamex_np
        rename.argtypes = (path_type, path_type, flags)
        args = (old, new, 0x00000004)  # RENAME_EXCL, macOS <sys/stdio.h>
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        rename = libc.renameat2
        rename.argtypes = (ctypes.c_int, path_type, ctypes.c_int, path_type, flags)
        args = (-100, old, -100, new, 1)  # AT_FDCWD, RENAME_NOREPLACE
    else:
        raise OSError(errno.ENOTSUP, "系统不支持防覆盖重命名，已停止。")
    rename.restype = ctypes.c_int
    if rename(*args):
        err = ctypes.get_errno()
        if err in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError(err, os.strerror(err), dst)
        raise OSError(err, os.strerror(err), src)


def _archive_path(path: Path) -> Path:
    """Check all components before resolving or operating on a selected archive."""
    path = Path(path).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    # macOS system temporary directories may start with /var or /tmp.
    if sys.platform == "darwin" and len(path.parts) > 1 and path.parts[1] in ("var", "tmp"):
        path = Path("/private") / path.relative_to("/")
    for ancestor in reversed(path.parents):
        if ancestor.is_symlink():
            raise ValueError("归档路径不能经过符号链接。")
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ValueError("请选择实际归档文件夹，不接受符号链接。")
    # Permit existing CLI inputs such as ../Archive, but only normalize after
    # checking every path component (including anything before a "..").
    return Path(os.path.normpath(path))


def rename_legacy(path: Path, check_stop=None) -> Path:
    """Rename one explicitly selected, complete v2 HTML archive in place."""
    match = _OLD.fullmatch(Path(path).name)
    if not match or ".." in Path(path).parts:
        raise ValueError("请选择一个旧版微信归档目录。")
    when = datetime.strptime(match[1], "%Y%m%d-%H%M%S")
    path = _archive_path(path)
    with _dir(path) as root:
        original = os.fstat(root)
        _check_tree(root, check_stop)
        _required(root, "index.html")
        with _dir("data", root) as data:
            names = [chat["name"] for chat in _catalog(data, check_stop)["chats"]]
        for name in _folders(names, when):
            if check_stop:
                check_stop()
            if not os.path.samestat(original, path.lstat()):
                raise ValueError("选中的归档已发生变化，请重新选择。")
            target = path.with_name(name)
            try:
                _rename_exclusive(path, target)
            except FileExistsError:
                continue
            return target
