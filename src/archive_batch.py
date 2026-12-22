"""A batch is a catalog plus standalone single-chat archives, never a second media tree."""
import ctypes
import os
import stat
import sys
import unicodedata


def _clone_reader(first, out, api):
    """Clone only an identical, freshly generated viewer. Never use a hard link."""
    if sys.platform != 'darwin':
        return False
    clone = getattr(ctypes.CDLL(None, use_errno=True), 'fclonefileat', None)
    if not clone:
        return False
    naming = api['naming']
    layout = naming.SINGLE
    expected = layout.reader(api['RESOURCE']/'index.html')
    api['guard'](out, len(expected))
    clone.argtypes = ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32
    clone.restype = ctypes.c_int
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with naming._dir(first) as src, naming._dir(out) as dst:
        with os.fdopen(os.open(layout.entry, flags, dir_fd=src), 'rb') as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ValueError("网页文件在导出期间发生变化。")
            if clone(stream.fileno(), dst, os.fsencode(layout.entry), 0) != 0:
                # External volumes may not support cloning. The normal writer
                # uses exclusive creation and will reject any existing target.
                return False
        with os.fdopen(os.open(layout.entry, flags, dir_fd=dst), 'rb') as target:
            if not stat.S_ISREG(os.fstat(target.fileno()).st_mode) or target.read(len(expected)+1) != expected:
                raise ValueError("网页文件在导出期间发生变化。")
    return True


def publish(out, index, summary, api, first=None):
    """First is a directory in this new batch, never in an input archive."""
    integrity = api['integrity']
    if index:
        integrity.write_copy_index(out, index, summary, api)
        if first is None or out == first or not _clone_reader(first, out, api):
            api['write_reader'](out, api['naming'].layout_for(out))
    integrity.seal(out, api, summary, announce=first is None)


def aggregate(parts, api):
    """Build the overview only from the actual exported or validated children."""
    naming = api['naming']
    invalid = api['integrity'].CheckFailed
    if not parts:
        raise invalid("未找到各聊天的文件夹。请复制完整的导出文件夹。")
    _, first, base = parts[0]
    summary = dict(base, version=2, chats=len(parts), messages=0, unreadable=0, missing=0)
    names, ids, chats = set(), set(), []
    for path, doc, info in parts:
        api['control'].check()
        name = unicodedata.normalize('NFC', path.name)
        key = unicodedata.normalize('NFKC', name).casefold()
        if not naming.valid_child(name) or key in names:
            raise invalid("聊天文件夹名称无效或重复。请保留导出时的名称。")
        names.add(key)
        if (info['chats'] != 1 or any(info[k] != base[k] for k in ('html', 'txt', 'sourceIssues'))
                or bool(doc) != base['html']):
            raise invalid("聊天文件夹与这次导出的格式不一致。")
        for field in ('messages', 'unreadable', 'missing'):
            if type(info[field]) is not int:
                raise invalid("子文件夹缺少导出统计。")
            summary[field] += info[field]
        if doc:
            if (doc.get('layout') != 'single' or len(doc['chats']) != 1
                    or any(doc.get(k) != first.get(k) for k in ('sourceSalt', 'mediaFilter', 'created'))):
                raise invalid("这些聊天不属于同一次导出。请复制完整的导出文件夹。")
            chat, = doc['chats']
            if chat['id'] in ids or 'folder' in chat:
                raise invalid("导出的聊天重复或目录信息有误。")
            ids.add(chat['id'])
            chats.append(dict(chat, folder=name))
    index = None
    if first:
        chats.sort(key=lambda c: (-c['latest'], c['id']))
        index = dict(first, layout='batch', integrityVersion=2, chats=chats,
                     unreadable=summary['unreadable'], missing=summary['missing'])
    return index, summary


def finish(out, parts, api):
    """All children have been independently sealed before this final step."""
    layout = api['naming'].BATCH
    index, summary = aggregate(parts, api)
    folder = api['output_subfolder'](out, layout.data)
    if index:
        api['emit_js'](folder/'index.js', 'window.WXIndex='+api['js_data'](index)+';\n')
        api['write_reader'](out, layout)
    api['integrity'].seal(out, api, summary)


def inspect(path, summary, api, require_web, children):
    naming, integrity = api['naming'], api['integrity']
    layout = naming.BATCH
    if require_web and not summary['html']:
        raise integrity.CheckFailed("这份归档只含 TXT。请选包含网页的完整导出文件夹。")
    index = None
    parts = []
    with naming._dir(path) as fd:
        if summary['html']:
            naming._required(fd, layout.entry)
            with naming._dir(layout.data, fd) as data:
                index = naming._catalog(data, api['control'].check, batch=True)
        elif os.path.lexists(path/layout.entry) or os.path.lexists(path/layout.data/'index.js'):
            raise integrity.CheckFailed("纯文字归档出现额外的网页文件。")
        # Do not follow paths provided by an imported catalog, even after a
        # successful checksum. Only use immediate children found on disk.
        for name in os.listdir(fd):
            api['control'].check()
            if name in (layout.data, layout.entry, '.DS_Store') or name.startswith('._'):
                continue
            if not naming.valid_child(unicodedata.normalize('NFC', name)):
                raise integrity.CheckFailed("请保留导出时的聊天文件夹名称。")
            child = path/name
            doc, info = integrity.inspect_archive(child, api, require_web, child=True)
            parts.append((child, doc, info))
    expected, totals = aggregate(parts, api)
    if integrity._json(expected) != integrity._json(index) or integrity._json(summary) != integrity._json(totals):
        raise integrity.CheckFailed("总网页或统计与各个聊天不一致。请复制完整的导出文件夹。")
    if children is not None:
        children.extend(parts)
    return index, summary


def first_output(path, out, parts):
    return None if path == parts[0][0] else out/parts[0][0].name


def destinations(path, out, parts):
    """Write a maintenance copy alongside the original, never inside it."""
    if parts[0][0] != path:
        out.mkdir(mode=0o700)
    for src, doc, info in parts:
        dest = out if src == path else out/src.name
        dest.mkdir(mode=0o700)
        yield src, dest, doc, info
