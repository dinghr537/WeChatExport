#!/usr/bin/env python3
"""WeChatExport — Offline HTML, TXT and media export for the owner's unencrypted iPhone WeChat backup.
Python 3.9+. No network. Run 'python3 wechat_txt.py --help' for the CLI.
No GUI or third-party exporter is required. No files in the source are modified.
"""
import argparse
import collections
import concurrent.futures
import contextlib
import ctypes
import datetime
import errno
import functools
import hashlib
import heapq
import html
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import select
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import unicodedata
from xml.parsers.expat import ExpatError
from urllib.parse import quote_from_bytes

FLOOR = 10 * (1024**3) + 128 * 1024**2
LIMIT = 16 * 1024**2
DEFAULT = Path.home() / "Library/Application Support/MobileSync/Backup"
DBNAME = re.compile(r'(?i)^(?:MM|message(?:[_-]?\d+)?|WCDB_Contact|contact|friend|(?:wcdb_)?session(?:abstract)?|MMContact)\.(?:sqlite3?|db)$')
CHAT = re.compile(r'^chat_([0-9a-f]{32})$', re.I)
WXDOMAIN = ('AppDomain-com.tencent.xin', 'AppDomainGroup-group.com.tencent.xin')
class Problem(Exception):
    pass

class LowSpace(Problem):
    pass

class ExportCancelled(Exception):
    pass

class ExportControl:
    """Cancellable GUI tasks keep the input pipe open as a stop signal."""
    stream = None
    output = None
    conversions = None
    next_update = 0
    published = None

    def record_copy(self,path):
        if self.published is not None:self.published.append(str(path))

    def requested(self):
        # After the single JSON line, the only expected event is EOF.
        return self.stream is not None and bool(select.select([self.stream], [], [], 0)[0])

    def check(self):
        if self.requested():
            raise ExportCancelled

    def progress_due(self):
        now=time.monotonic()
        if now<self.next_update:return False
        self.next_update=now+0.5
        return True

control = ExportControl()

def log(s):
    print(s, file=sys.stderr, flush=True)

def guard(folder, more=0):
    control.check()
    if folder.is_symlink():
        raise Problem("写入目录是符号链接，已停止。请选择实际文件夹。")
    if shutil.disk_usage(folder).free < FLOOR + more:
        raise LowSpace(f"继续写入将让磁盘剩余空间低于约 {FLOOR/1e9:.1f} GB。为避免写满磁盘，已停止。请释放空间或换个位置。原备份未改动。")

def output_subfolder(root, name, child=None):
    """Create only real directories under the private archive, never follow links."""
    with contextlib.ExitStack() as stack:
        fd=stack.enter_context(naming._dir(root))
        parts=(name,child) if child is not None else (name,)
        for part in parts:
            if not part or part in ('.','..') or '/' in part:
                raise Problem('输出目录名称无效。')
            try:os.mkdir(part,mode=0o700,dir_fd=fd)
            except FileExistsError:pass
            fd=stack.enter_context(naming._dir(part,fd))
    return root.joinpath(*parts)

def quoted(name):
    return '"' + name.replace('"', '""') + '"'

def num(v):
    try:
        return int(v or 0)
    except (ValueError, TypeError, OverflowError):
        return 0

def time_millis(column):
    # Compare in one unit before SQLite MAX/ORDER BY, including mixed TEXT and
    # INTEGER columns. Keep sub-second precision until all shards are merged.
    n=f'CAST({column} AS INTEGER)'
    return (f"CASE WHEN typeof({column})='text' AND trim({column}) GLOB '*[^0-9]*' THEN 0 "
            f"WHEN {n} BETWEEN 1 AND 32503679999 THEN {n} * 1000 "
            f"WHEN {n} BETWEEN 100000000001 AND 32503679999999 THEN {n} ELSE 0 END")

def clean(s, n=180):
    return " ".join("".join(c for c in s if c >= ' ' and c not in '\u202a\u202b\u202d\u202e\u2066\u2067\u2068\u2069').split())[:n].strip()

def leaf(s):
    # Bound both UTF-8 and decomposed file name lengths on APFS.
    s = re.sub(r'[/\\:*?"<>|\x00-\x1f]', '_', clean(s)).strip('. ')
    return unicodedata.normalize('NFD', s).encode()[:136].decode('utf-8','ignore').strip() or "会话"

def checksum(user):
    return hashlib.md5(user.encode('utf-8')).hexdigest()

# Always load sibling code from the app, never from a backup or working directory.
import importlib.util

def sibling(name):
    path=Path(__file__).resolve().with_name(name+'.py')
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

codec=sibling('message_dictionary')
naming=sibling('archive_names')
quotes=sibling('quote_text')
integrity=sibling('archive_integrity')
batch_archive=sibling('archive_batch')
decoder=codec.Decoder()
zstdlib=codec.zstdlib
unpack=decoder.unpack

def string(v):
    if isinstance(v, str): return v
    if isinstance(v,bytes):
        b=unpack(v)
        if b is None: return ''
        try: return b.decode('utf-8')
        except UnicodeError: return ''
    return '' if v is None else str(v)

def prototext(blob):
    """Decode short, length-delimited text fields only. No object deserialization."""
    if not isinstance(blob,bytes) or len(blob)>1048576:return {}
    b=unpack(blob)
    if b is None:return {}
    def var(pos):
        value=0
        for offset in range(0,70,7):
            x=b[pos]; pos+=1
            value |= (x&127)<<offset
            if x<128:return value,pos
        raise ValueError
    result={}; pos=0
    try:
        for _ in range(128):
            if pos>=len(b):break
            tag,pos=var(pos)
            field,wt=divmod(tag,8)
            if not field:break
            if wt==0: _,pos=var(pos)
            elif wt in (1,5):pos+=8 if wt==1 else 4
            elif wt==2:
                n,pos=var(pos)
                if n>len(b)-pos:break
                if field in (1,2,3,4) and 0<n<1024:
                    s=string(b[pos:pos+n])
                    if s and all(ord(c)>=32 or c in '\t\n\r' for c in s):
                        result[field]=clean(s)
                pos+=n
            else:break
    except (ValueError,IndexError):pass
    return result

def ro(p, immutable=True):
    # Quote just the absolute filesystem path. Path.as_uri in Python 3.14
    # imports the HTTP client, which the offline worker intentionally omits.
    uri = 'file://' + quote_from_bytes(os.fsencode(p.resolve())) + '?mode=ro' + ('&immutable=1' if immutable else '')
    db=sqlite3.connect(uri,uri=True,timeout=1)
    if control.stream is not None:
        db.set_progress_handler(control.requested, 20000)
    db.execute('PRAGMA query_only=ON')
    db.execute('PRAGMA trusted_schema=OFF')
    db.execute('PRAGMA temp_store=MEMORY')
    db.execute('PRAGMA cache_size=-2048')
    db.text_factory=safe_utf8
    return db

def safe_utf8(b):
    try:return b.decode('utf-8')
    except UnicodeError:return b

def checkdb(path):
    with path.open('rb') as fh:
        if fh.read(16)!=b'SQLite format 3\0':
            raise Problem("无法识别数据库头。请使用未加密的本地备份。")

def file_ok(path):
    return not path.is_symlink() and path.is_file()

def archive_kind(folder):
    if os.path.lexists(folder/integrity.MARKER):return 'partialArchive'
    if (os.path.lexists(folder/naming.BATCH.entry)
            or os.path.lexists(folder/naming.BATCH.data)
            or os.path.lexists(folder/naming.SINGLE.entry)
            or os.path.lexists(folder/naming.SINGLE.data)
            or os.path.lexists(folder/integrity.MANIFEST)
            or (os.path.lexists(folder/'index.html') and not (folder/'data').is_symlink()
                and os.path.lexists(folder/'data/index.js'))):
        return 'archive'
    return None

def check_destination(parent,source=None,root=None):
    """Check fixed markers on the destination path without enumerating its ancestors."""
    try:
        dest=Path(parent).expanduser().resolve(strict=True)
        if not dest.is_dir() or not os.access(dest,os.W_OK | os.X_OK):
            raise Problem('这个位置不能保存文件。请选择一个可以写入的本机文件夹。')
        sources=[Path(p).expanduser().resolve() for p in (source,root) if p is not None]
        for folder in (dest,*dest.parents):
            if (any(folder==src or (src.exists() and folder.samefile(src)) for src in sources)
                    or (folder.name.casefold()=='backup' and folder.parent.name.casefold()=='mobilesync')
                    or os.path.lexists(folder/'Manifest.db')):
                raise Problem('这里是备份目录。为保护原备份，请选择备份以外的位置，例如「下载」。')
            if archive_kind(folder):
                raise Problem('这里已有导出的聊天。请选它的上一级或其他文件夹，以免影响原有文件的校验。')
        return dest
    except (OSError,RuntimeError):
        raise Problem('保存位置无法访问。请检查磁盘是否已连接，或选择其他文件夹。') from None

def destination_status(parent,source):
    result=dict(freeBytes=None,reserveBytes=FLOOR,problem='')
    try:
        dest=check_destination(parent,source)
        result['freeBytes']=shutil.disk_usage(dest).free
    except Problem as exc:result['problem']=str(exc)
    except OSError:result['problem']='无法确认磁盘的可用空间，请选择其他保存位置。'
    return result

def physical(root, ident):
    if not re.fullmatch('[0-9a-fA-F]{40}',ident):return None
    d=root/ident[:2]
    if d.is_symlink():return None
    for p in (d/ident,root/ident):
        if file_ok(p):return p
    return None

def source_folders(root, skipped=None):
    """Recognize the selected folder or its immediate backups, never a parent."""
    if file_ok(root/'Manifest.db'):
        return [root],False
    entries=list(root.iterdir())
    raw=root if any(DBNAME.fullmatch(x.name) and file_ok(x) for x in entries) else None
    db=root/'DB'
    if not raw and not db.is_symlink() and db.is_dir() and any(DBNAME.fullmatch(x.name) and file_ok(x) for x in db.iterdir()):
        raw=db
    if raw and skipped is None:return [raw],True
    folders=[]
    for entry in entries:
        control.check()
        try:
            if not entry.is_symlink() and entry.is_dir() and file_ok(entry/'Manifest.db'):
                folders.append(entry)
        except OSError as error:
            # Only the picker may show partial results. Never silently choose
            # a different backup when resolving a source for an export.
            if skipped is None:raise
            skipped.add('permission' if isinstance(error,PermissionError) else 'unreadable')
    return folders,raw is not None

def backup_metadata(path):
    limit=64*1024**2 if path.name=='Manifest.plist' else LIMIT
    try:
        if not file_ok(path):return {}
        with os.fdopen(os.open(path,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK),'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:return {}
            data=stream.read(limit+1)
        if len(data)>limit:return {}
        values=plistlib.loads(data)
        if isinstance(values,dict):return values
    except (OSError,ValueError,TypeError,OverflowError,RecursionError,plistlib.InvalidFileException,ExpatError):
        pass
    return {}

def unfinished(status):
    state=status.get('SnapshotState')
    return isinstance(state,str) and state.strip().casefold() in {
        'pending','running','in progress','inprogress','uploading','failed','interrupted','incomplete'
    }

def describe_device(folder,relative=''):
    info=backup_metadata(folder/'Info.plist')
    manifest=backup_metadata(folder/'Manifest.plist')
    status=backup_metadata(folder/'Status.plist')
    labels=(clean(' '.join(v.split()),80) for v in (info.get('Device Name'),info.get('Display Name'))
            if isinstance(v,str))
    name=next(filter(None,labels),None)
    version=info.get('Product Version')
    if not isinstance(version,str) or not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,3}){0,3}',version):
        version=''
    date=next((int(v.replace(tzinfo=datetime.timezone.utc).timestamp())
               for v in (info.get('Last Backup Date'),status.get('Date'),manifest.get('Date'))
               if isinstance(v,datetime.datetime)), None)
    return dict(folder=relative,name=name or 'iPhone 备份',autoName=name is None,
                date=date,version=version,encrypted=bool(manifest.get('IsEncrypted')),
                unfinished=unfinished(status),unknownStatus='IsEncrypted' not in manifest,raw=False)

def backup_choices(source):
    root=Path(source).expanduser()
    skipped=set()
    try:
        if root.is_symlink():return dict(items=[],needsAccess=False,issue='link')
        existing=archive_kind(root)
        if existing:return dict(items=[],needsAccess=False,issue=existing)
        folders,raw=source_folders(root,skipped)
    except FileNotFoundError:
        return dict(items=[],needsAccess=False)
    except PermissionError:
        return dict(items=[],needsAccess=True)
    except OSError:
        return dict(items=[],needsAccess=False,issue='unreadable')
    if not folders and not raw and skipped:
        if 'permission' in skipped:return dict(items=[],needsAccess=True)
        return dict(items=[],needsAccess=False,issue='unreadable')
    items=[]
    for folder in folders:
        control.check()
        items.append(describe_device(folder,'' if folder==root else folder.name))
    items.sort(key=lambda v:(v['date'] is None,-(v['date'] or 0),v['name'],v['folder']))
    if raw:
        # Preserve the exact scope chosen by the user, including sibling media
        # only when the selected folder itself contains DB/.
        items.append(dict(folder='',name='微信数据库',date=None,version='',encrypted=False,raw=True,
                          unfinished=False,unknownStatus=False))
    result=dict(items=items,needsAccess=False)
    if skipped:result['issue']='partial'
    return result

def locate(source):
    root=Path(source).expanduser().resolve()
    if root.name.lower()=='manifest.db' and root.is_file(): root=root.parent
    if not root.is_dir():raise Problem("找不到所选的备份文件夹。请确认磁盘已连接，或重新选择备份。")
    candidates,raw=source_folders(root)
    if len(candidates)>1:raise Problem("发现多份设备备份。请进入 Backup，选择要导出的那一份。")
    if not candidates:raise Problem("所选位置没有可识别的备份。请选择完整的访达备份或单独保存的微信数据库文件夹。")
    root=candidates[0]
    if raw:return root,True
    if unfinished(backup_metadata(root/'Status.plist')):
        raise Problem("这份备份尚未完成。请等访达完成备份后重新查找，或选择另一份已完成的备份。")
    if backup_metadata(root/'Manifest.plist').get('IsEncrypted'):
        raise Problem("所选备份已加密。请改选一份未加密的本机备份，应用不需要你的密码。")
    checkdb(root/'Manifest.db')
    return root,False

def discover(root,raw,issues,temp,manifest_info,requested):
    files=collections.defaultdict(dict)
    if raw:
        byname={}
        for p in root.iterdir():
            k=p.name.lower()
            if DBNAME.fullmatch(k.removesuffix('-wal')):
                byname[k]=p if k not in byname else None
        for k,v in byname.items():
            if k.endswith('-wal') and DBNAME.fullmatch(k[:-4]) and k[:-4] not in byname:
                issues['databases']+=1
            if not DBNAME.fullmatch(k):continue
            if v is None or not file_ok(v):
                issues['databases']+=1
                continue
            wal=byname.get(k+'-wal')
            if k+'-wal' in byname and (wal is None or not file_ok(wal)):
                issues['wal']+=1
                wal=None
            files['local'][k]=(v,wal)
        return files
    manifest=root/'Manifest.db'
    extra=root/'Manifest.db-wal'
    if os.path.lexists(extra) and not file_ok(extra):issues['wal']+=1
    manifest,imm=stage(manifest,extra if file_ok(extra) else None,temp)
    manifest_info.extend((manifest,imm))
    with contextlib.closing(ro(manifest,imm)) as c:
        rows=c.execute("""SELECT fileID,relativePath,domain FROM Files
          WHERE domain IN (?,?) AND (relativePath LIKE '%/DB/%.sqlite%' OR relativePath LIKE '%/DB/%.db%')""",WXDOMAIN)
        if not imm and staged_log_gap(manifest):
            issues['wal']+=1
        lookup={}
        owners={}
        for fid,rel,domain in rows:
            if not isinstance(rel,str) or not isinstance(domain,str):continue
            parts=PurePosixPath(rel).parts
            if len(parts)<3 or parts[-2].lower()!='db' or '..' in parts:continue
            base=parts[-1].lower()
            if not DBNAME.fullmatch(base.removesuffix('-wal')):continue
            account=domain+'/'+ '/'.join(parts[:-2])
            key=account,base
            path=physical(root,fid) if isinstance(fid,str) else None
            # Two paths for one logical DB, or one file claimed by multiple
            # accounts, is not sufficient evidence to associate either copy.
            if path and owners.setdefault(path,key)!=key:
                lookup[owners[path]]=None
                path=None
            lookup[key]=path if key not in lookup or lookup[key]==path else None
        selected_tags={sid.split('.')[0] for sid in requested} if requested else None
        for (acc,k),f in lookup.items():
            selected=not selected_tags or hashlib.sha256(acc.encode()).hexdigest()[:12] in selected_tags
            if k.endswith('-wal'):
                if selected and (acc,k[:-4]) not in lookup:issues['databases']+=1
                continue
            if not f:
                if selected:issues['databases']+=1
                continue
            wal=lookup.get((acc,k+'-wal'))
            if selected and (acc,k+'-wal') in lookup and wal is None:
                issues['wal']+=1
            files[acc][k]=(f,wal)
    if not files and any(issues.values()):raise Problem(integrity.source_warning(issues)+"未找到可读取的数据库。")
    if not files:raise Problem("这份备份中没有找到支持的微信聊天数据库。请核对设备、备份日期和是否含微信。")
    return files

def check_source(before,after):
    if (not os.path.samestat(before,after) or before.st_size!=after.st_size
            or before.st_mtime_ns!=after.st_mtime_ns or before.st_ctime_ns!=after.st_ctime_ns):
        raise Problem("读取时文件发生变化，已停止复制。请等备份完成后重新读取。")

def copy_bytes(src,dest,before,stage_label="正在复制媒体或附件"):
    """Copy a stable regular file to a new, unpublished file."""
    if not stat.S_ISREG(before.st_mode):
        raise Problem("只能复制本地普通文件。")
    def open_source(name,flags):
        return os.open(name,flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    with open(src,'rb',opener=open_source) as inp,dest.open('xb') as out:
        check_source(before,os.fstat(inp.fileno()))
        copied=0
        while copied<before.st_size:
            control.check()
            chunk=inp.read(min(4*1024**2,before.st_size-copied))
            if not chunk:raise Problem("文件没有读完。请确认备份完整后重试。")
            guard(dest.parent,len(chunk))
            out.write(chunk)
            copied+=len(chunk)
            if before.st_size>=8*1024**2 and control.progress_due():
                log(f"{stage_label} · 当前文件 {copied*100//before.st_size}%")
        check_source(before,os.fstat(inp.fileno()))
    check_source(before,src.lstat())

def stage(main,wal,temp):
    if main.is_symlink():raise Problem("不能读取链接到其他位置的数据库。")
    checkdb(main)
    if not wal or not wal.lstat().st_size:return main,True
    # SQLite needs adjacent WAL names. Copy only the necessary pair, not the backup.
    main_info,wal_info=main.lstat(),wal.lstat()
    try:
        target=Path(tempfile.mkdtemp(dir=temp))/'main.sqlite'
        guard(target.parent,main_info.st_size + wal_info.st_size)
        copy_bytes(main,target,main_info,"正在准备读取聊天数据库")
        copy_bytes(wal,Path(str(target)+'-wal'),wal_info,"正在准备读取数据库日志")
        check_source(main_info,main.lstat())
        return target,False
    except (OSError,LowSpace) as err:
        # A full staging volume must not be mistaken for a bad, skippable database.
        if isinstance(err,LowSpace) or err.errno in (errno.ENOSPC,errno.EDQUOT):
            raise LowSpace("Mac 上的临时空间不足。请先为读取备份腾出空间，原备份未更改。") from None
        raise


def staged_log_gap(main):
    """Check only the private copy, after SQLite has read its schema.

    SQLite can silently stop at the last valid commit. Its own freshly built
    wal-index records how many frames it accepted (sqlite.org/walformat.html).
    Never read a source -shm file or try to apply any frames ourselves.
    """
    wal=main.with_name(main.name+"-wal")
    try:
        with wal.open("rb") as log:
            size=os.fstat(log.fileno()).st_size
            if not size:return False
            header=log.read(32)
            if (len(header)!=32 or int.from_bytes(header[:4],"big") not in (0x377f0682,0x377f0683)
                    or int.from_bytes(header[4:8],"big")!=3007000):
                return True
            page=int.from_bytes(header[8:12],"big")
            if not 512<=page<=65536 or page & (page-1):return True
            if size==32:return False
            with main.with_name(main.name+"-shm").open("rb") as index:
                info=index.read(40)
            if len(info)!=40 or int.from_bytes(info[:4],sys.byteorder)!=3007000 or info[12]!=1:
                return True
            accepted=int.from_bytes(info[16:20],sys.byteorder)
            offset=32+accepted*(24+page)
            if offset>size or (accepted and info[32:40]!=header[16:24]):return True
            # A reset can leave full pages from a previous generation. Also
            # allow complete, uncommitted frames left by an interrupted writer.
            while offset<size:
                control.check()
                log.seek(offset)
                frame=log.read(24)
                if len(frame)<24:return True
                if frame[8:16]!=header[16:24]:return False
                offset+=24+page
                if offset>size or int.from_bytes(frame[4:8],"big"):return True
        return False
    except OSError:
        return True


def columns(db,table):
    return {r[1].lower():r[1] for r in db.execute('PRAGMA table_xinfo('+quoted(table)+')') if isinstance(r[1],str)}

def pick(cols,*names,default='NULL'):
    return next((quoted(cols[n.lower()]) for n in names if n.lower() in cols),default)

def collect_names(db,tables,book):
    for table in tables:
        if table.lower() not in ('friend','contact','session','sessionabstract','sessiontable','wcsession','wcsessiontable','contacttable','wcdb_contact','chatsession'):continue
        c=columns(db,table)
        user=pick(c,'username','m_nsusername','usrname','strusername','talker','strUsrName','user_name')
        if user=='NULL':continue
        fields=[user,pick(c,'remark','strremark','remarkname','conremark','m_nsRemark','displayname'),
                pick(c,'nickname','strnickname','m_nsNickName','name','sessionname'),
                pick(c,'alias','aliasname','m_nsAlias','stralias'),pick(c,'dbcontactremark')]
        for u,rem,nick,alias,blob in db.execute('SELECT '+','.join(fields)+' FROM '+quoted(table)):
            username=string(u).strip()
            if not username or len(username)>512 or '\0' in username:continue
            data=prototext(blob)
            labels=[clean(string(rem)),data.get(3),clean(string(nick)),data.get(1),clean(string(alias)),data.get(2),data.get(4)]
            key=checksum(username)
            old=book.get(key,('',[]))[1]
            if table.lower()=='friend':labels+=old
            else:labels=old+labels
            book[key]=(username,list(dict.fromkeys(v for v in labels if v and v!=username)))

def fields(c):
    return dict(rowkey=next((a for a in ('_rowid_','rowid','oid') if a not in c),None),
        stamp=pick(c,'createtime','create_time','msggentime','timestamp'),
        local=pick(c,'meslocalid','msglocalid','localid','local_id','id',default='0'),
        content=pick(c,'message','content','strcontent','msgcontent','msg_content'),
        kind=pick(c,'type','msgtype','localtype','msg_type',default='1'),
        who=pick(c,'des','direction'), sender=pick(c,'issender','is_sender'))

@functools.lru_cache(maxsize=1)
def system_timezone():
    # On macOS the implicit local-time conversion checks system settings for
    # every row. Load the complete time zone once, including historical DST.
    try:
        from zoneinfo import ZoneInfo
        with open('/etc/localtime','rb') as stream:
            return ZoneInfo.from_file(stream)
    except (ImportError,OSError,ValueError,OverflowError):
        return None

def short_time(s):
    if not s:return '时间未知'
    zone=None if 'TZ' in os.environ else system_timezone()
    try:return datetime.datetime.fromtimestamp(s,zone).isoformat(' ',timespec='seconds')[:19]
    except (ValueError,OSError,OverflowError):return '时间未知'

class SourceChanged(Problem):
    def __init__(self,reason=None):
        super().__init__(reason or '这份备份在读取期间发生了变化。请等备份完成后点「重新读取」，再核对要导出的聊天。')

class SourceSnapshot:
    """An in-session change detector for source files, never a content guarantee."""
    def __init__(self,root,raw,expected):
        self.root,self.raw,self.expected=root,raw,expected
        self.paths=()
        self.base=self.signature()

    def signature(self):
        # Exclude access times, staged copies, unrelated media and Finder files.
        # A raw directory can acquire new shards/WALs without a manifest update.
        if self.raw:
            files=sorted(p for p in self.root.iterdir() if DBNAME.fullmatch(p.name.lower().removesuffix('-wal')))
        else:
            files=[self.root/name for name in ('Manifest.db','Manifest.db-wal','Manifest.plist','Info.plist','Status.plist')]
            files.extend(self.paths)
        folder=self.root.stat()
        digest=hashlib.sha256(repr((folder.st_dev,folder.st_ino)).encode())
        for path in files:
            control.check()
            try:
                item=path.lstat()
                stamp=(item.st_dev,item.st_ino,item.st_size,item.st_mtime_ns,item.st_ctime_ns)
            except FileNotFoundError:stamp=None
            digest.update(repr((path.name,stamp)).encode())
        return digest.hexdigest()

    def capture(self,files):
        if self.signature()!=self.base:raise SourceChanged()
        if not self.raw:
            self.paths=sorted({p for group in files.values() for pair in group.values() for p in pair if p})
        self.token=self.signature()
        if self.expected is not None and self.token!=self.expected:raise SourceChanged()

    def validate(self):
        try:
            if self.signature()!=self.token:raise SourceChanged()
        except OSError:
            raise SourceChanged("备份已无法访问。请检查磁盘是否仍然连接，或重新选择备份。") from None

def index_files(root,raw,stack,warnings,requested=None,accounts=None,snapshot=None):
    records={}
    library={}
    temp=stack.enter_context(tempfile.TemporaryDirectory(prefix='wechat-txt-'))
    manifest_info=[]
    issues=dict(databases=0,tables=0,wal=0)
    files=discover(root,raw,issues,temp,manifest_info,requested)
    if snapshot:snapshot.capture(files)
    for idx, (acct,group) in enumerate(sorted(files.items()),1):
        control.check()
        tag=hashlib.sha256(acct.encode()).hexdigest()[:12]
        if accounts is not None:accounts[tag]=acct
        if requested and not any(i.startswith(tag+'.') for i in requested): continue
        book={}
        log(f"正在读取第 {idx} 个微信账号的聊天列表…")
        for number,(key,(path,wal)) in enumerate(sorted(group.items()),1):
            try:
                p,imm=stage(path,wal,temp)
                db=stack.enter_context(contextlib.closing(ro(p,imm)))
                tables=[t[0] for t in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL TABLE%'") if isinstance(t[0],str)]
                if not imm and staged_log_gap(p):
                    issues['wal']+=1
                collect_names(db,tables,book)
            except LowSpace:
                raise
            except (Problem,sqlite3.Error,OSError):
                control.check()
                issues['databases']+=1
                continue
            for t in tables:
                control.check()
                match=CHAT.fullmatch(t)
                if not match:continue
                digest=match[1].lower()
                sid=tag+'.'+digest
                try:
                    f=fields(columns(db,t))
                    if f['content']=='NULL' or f['stamp']=='NULL':
                        issues['tables']+=1
                        continue
                    # A malformed table cannot have been selected in the GUI. Report
                    # skipped schemas for the selected account without reading other chats.
                    if requested and sid not in requested:continue
                    n,latest=db.execute('SELECT COUNT(*),MAX('+time_millis(f['stamp'])+') FROM '+quoted(t)).fetchone()
                except sqlite3.Error:
                    control.check()
                    issues['tables']+=1
                    continue
                if n==0:continue
                row=records.setdefault(sid,{'id':sid,'count':0,'latest':0})
                row['count']+=n
                row['latest']=max(row['latest'],latest//1000)
                library.setdefault(sid,[]).append((db,t,f,book))
            if len(group)>1:log(f"已扫描 {number}/{len(group)} 个数据文件，找到 {len(records)} 个聊天")
        account=book.get(acct.split('/')[-1].lower())
        account_name=account[1][0] if account and account[1] else ''
        label=account_name or f'账户 {idx}'
        for sid,v in records.items():
            if not sid.startswith(tag+'.'):continue
            digest=sid.split('.')[1]
            user,labels=book.get(digest,('',[]))
            kind=('group' if user.lower().endswith(('@chatroom','@im.chatroom','@openim.chatroom')) else
                  'official' if user.startswith('gh_') else 'person' if user else 'unknown')
            display=labels[0] if labels else (clean(user) or ('未识别的聊天 '+digest[:10]))
            v.update(account=label+' · '+tag[:6],name=display,user=clean(user) or digest,
                aliases=' · '.join(labels[1:]),kind=kind)
            # Mark only generated placeholders. Never infer from a contact's spelling.
            v['autoAccount']=not bool(account_name)
            if not labels and not clean(user):v['autoName']=True
    notice=integrity.source_warning(issues)
    if notice:warnings.append(notice)
    if not records:
        if notice:raise Problem(notice+"没有找到可读取的聊天。请确认备份已完成。")
        if requested:raise Problem("找不到已选聊天，请重新读取同一份备份。")
        raise Problem("没有找到能读取的微信聊天。请核对备份日期和设备，或改选另一份包含微信记录的备份。")
    if snapshot:snapshot.validate()
    return sorted(records.values(),key=lambda x:(-x['latest'],x['name'],x['id'])),library,manifest_info,issues

def local_order(local):
    # Do not turn a corrupt local ID like '12x' into media number 12.
    return (f"CASE WHEN typeof({local})='text' AND trim({local}) GLOB '*[^0-9]*' THEN 0 "
            f"ELSE COALESCE(CAST({local} AS INTEGER),0) END")

def ordered_messages(sources, recent=0):
    """Use the identical order for export, enhancement and the optional preview."""
    def shard(db,t,f,book):
        local=f['local']
        order=local_order(local)
        table=quoted(t)
        stamp=time_millis(f['stamp'])
        payload=','.join(f[key] for key in ('content','kind','who','sender'))
        key=f.get('rowkey')
        if key:
            # Sorting entire messages can retain gigabytes of text in SQLite's
            # private in-memory sorter. Fetch each body only when its turn comes.
            direction=' DESC' if recent else ''
            sql=(f'SELECT {stamp},{local},{key} FROM {table} ORDER BY 1{direction},'
                 f'{order}{direction},3{direction}')
            try:
                keys=db.execute(sql+' LIMIT ?', (recent,)) if recent else db.execute(sql)
            except sqlite3.OperationalError as exc:
                if 'no such column:' not in str(exc):raise
            else:
                lookup=f'SELECT {payload} FROM {table} WHERE {key}=?'
                reader=db.cursor()
                for millis,identifier,rowid in keys:
                    row=reader.execute(lookup,(rowid,)).fetchone()
                    if row is None:raise SourceChanged()
                    msg,typ,des,sender=row
                    yield millis,num(identifier),msg,num(typ),des,sender
                return
        # A WITHOUT ROWID table (or one that shadows every rowid alias) has
        # no guaranteed single key. Retain the exact same order for preview.
        rows=db.execute(f'SELECT {stamp},{local},{payload} FROM {table} NOT INDEXED ORDER BY 1,{order}')
        if recent:rows=reversed(collections.deque(rows,maxlen=recent))
        for millis,identifier,msg,typ,des,sender in rows:
            yield millis,num(identifier),msg,num(typ),des,sender

    streams=reversed(sources) if recent else sources
    ordered=heapq.merge(*(shard(*part) for part in streams),key=lambda row:(row[0],row[1]),reverse=bool(recent))
    if recent:ordered=reversed(list(itertools.islice(ordered,recent)))
    for stamp,local,msg,typ,des,sender in ordered:
        yield stamp//1000,local,msg,typ,des,sender

def read_part(s,tag):
    m=re.search(r'<'+tag+r'(?=\s|>)[^>]*>(.*?)</'+tag+r'\s*>',s,flags=re.I|re.S)
    if not m:return ''
    value=m[1].strip()
    if value.startswith('<![CDATA[') and value.endswith(']]>'):value=value[9:-3]
    return html.unescape(value).strip()

TYPES={3:"图片",34:"语音",37:"好友验证",40:"联系人",42:"名片",43:"视频",47:"表情",48:"位置",49:"分享或文件",
       50:"音视频通话",51:"状态通知",53:"群通话",62:"短视频",10000:"系统",10002:"系统通知"}
import zlib
ZMAGIC=b'\x28\xb5\x2f\xfd'
NEEDS_DICTIONARY_5='需要 Zstd 字典（编号 5）'
def decode_body(msg):
    """Strict decoding. Unknown bytes never become plausible-looking chat text."""
    if msg is None or msg==b'' or msg=='':return '','',False
    if isinstance(msg,str) and '\0' not in msg:return msg,'',False
    repaired=False
    if isinstance(msg,bytes):
        b=msg
        if b.startswith(ZMAGIC):
            z=zstdlib()
            if not z:return '',('应用内的消息解压组件不可用' if BUNDLED else '缺少本机 Zstd 解码库'),False
            did=z.ZSTD_getDictID_fromFrame(b,len(b))
            if did and (did!=5 or not decoder.ready):
                return '',NEEDS_DICTIONARY_5 if did==5 else f'需要 Zstd 字典（编号 {did}）',False
            value=unpack(b)
            if value is None:
                sz=z.ZSTD_getFrameContentSize(b,len(b))
                if LIMIT<sz<(1<<64)-2:return '','消息解压后超过大小限制',False
                return '','Zstd 解压失败',False
            b=value
        elif b.startswith((b'\x1f\x8b\x08',b'\x78\x01',b'\x78\x9c',b'\x78\xda',b'\x78\x5e')):
            try:
                decomp=zlib.decompressobj(47)
                unpacked=decomp.decompress(b,LIMIT+1)
                if decomp.eof and not decomp.unused_data and 0<len(unpacked)<=LIMIT:
                    b=unpacked
                    repaired=True
            except zlib.error:pass
        try:
            if b.startswith((b'\xff\xfe',b'\xfe\xff')):
                value=b.decode('utf-16')
                repaired=True
            else:value=b.decode('utf-8')
        except UnicodeError:
            return '','未识别的二进制内容',False
    else:value=str(msg)
    if '\0' in value:
        value=value.rstrip('\0')
        if '\0' in value or not value or any(ord(ch)<32 and ch not in '\n\t\r' for ch in value):
            return '','正文含二进制分隔符',False
        repaired=True
    if not value:return '','解码后没有正文',False
    return value,'',repaired

def diagnose(rows,library,root,raw,manifest):
    total=fixed=candidates=recovered=textCandidates=textRecovered=0
    counts=collections.Counter()
    for i,row in enumerate(rows,1):
        control.check()
        if i==1 or i%10==0:log(f"正在检查第 {i}/{len(rows)} 个聊天，已读 {total:,} 条消息")
        for db,t,f,book in library[row['id']]:
            sql="SELECT {content},{kind} FROM "+quoted(t)
            for body,typ in db.execute(sql.format(**f)):
                if total%256==0:control.check()
                if total and total%10000==0:log(f"正在检查第 {i}/{len(rows)} 个聊天，已读 {total:,} 条消息")
                _,err,repaired=decode_body(body)
                total+=1
                if codec.frame_id(body)==5:
                    text=(num(typ)&65535)==1
                    candidates+=1
                    textCandidates+=text
                    if not err and decoder.ready:
                        recovered+=1
                        textRecovered+=text
                        fixed+=1
                elif repaired and not err:
                    fixed+=1
                if err:
                    kind=num(typ)&65535
                    category='文字' if kind==1 else TYPES.get(kind,'其他')
                    counts[category+' · '+err]+=1
    if total!=sum(r['count'] for r in rows):raise Problem("检查时数据有变化，请重新加载备份。")
    skipped=sum(counts.values())
    note='仅检查消息正文。图片、视频、语音和附件原件是否还在备份里，需另行核对。'
    if candidates and not decoder.ready:
        note='检测到需要微信 5 号字典的消息。'+decoder.message
    return dict(total=total,skipped=skipped,fixed=fixed,counts=dict(counts),note=note,
                previousSkipped=skipped+fixed,dictReady=decoder.ready,candidates=candidates,
                recovered=recovered,textCandidates=textCandidates,textRecovered=textRecovered)

def message_direction(des,sender):
    # Invalid or missing direction markers must not silently turn into "me".
    value=des if des is not None else sender
    if isinstance(value,bytes):value=value.decode('ascii','replace')
    if isinstance(value,str):value=value.strip()
    if value not in (0,1,'0','1'):return None
    return int(value) if des is not None else 1-int(value)

MEMBER_PREFIX=re.compile(r'^([A-Za-z0-9_.@-]{2,128})(?::|\*#\*)\r?\n')

def member_prefix(raw,group,book):
    match=MEMBER_PREFIX.match(raw)
    if match and (group or match[1].startswith('wxid_') or checksum(match[1]) in book):
        return match

def render(msg,typ,des,sender,row,book,issue=""):
    direction=message_direction(des,sender)
    system=typ&0xffff in (10000,10002)
    group=row['kind']=='group'
    who=('系统' if system else '我' if direction==0 else '方向未知' if direction is None
         else '群成员' if group else row['name'] if row['kind']!='unknown' else '对方')
    if issue:
        label='文字' if typ&0xffff==1 else TYPES.get(typ&0xffff,'消息')
        return who,'['+label+' · '+issue+']',1
    raw=msg
    if direction==1 and not system and (group or row['kind']=='unknown'):
        m=member_prefix(raw,group,book)
        if m:
            label=book.get(checksum(m[1]),('',[]))[1]
            who=(label[0]+' ('+m[1]+')') if label else m[1]
            raw=raw[m.end():]
    if typ&0xffff==1:
        return who,raw if raw else '[空文本]',0
    base=typ&0xffff
    if system:
        return who,quotes.system_text(raw),0
    if base==49:
        reply=quotes.render_reply(raw)
        if reply is not None:return who,reply,0
        title=read_part(raw,'title')
        detail=read_part(raw,'des')
        subtype=read_part(raw,'type')
        ref=read_part(raw,'refermsg')
        quote_text=quotes.summarize(read_part(ref,'content'),read_part(ref,'type')) if ref else ''
        label={'5':'链接','6':'文件','19':'聊天记录','33':'小程序','36':'小程序','57':'引用','2000':'转账','2001':'红包'}.get(subtype,'分享')
        parts=[s for s in [title,detail,read_part(raw,'url') if subtype=='5' else '',('引用内容：'+quote_text) if quote_text else ''] if s]
        if not parts and raw and not raw.lstrip().startswith('<'):parts=[raw]
        return who,'['+label+'] '+ '\n'.join(dict.fromkeys(parts)),0
    label=TYPES.get(base,'消息类型 '+str(typ))
    extra=raw if raw and not raw.lstrip().startswith('<') and (base not in TYPES or base==50) else ''
    return who,'['+label+']'+(' '+extra if extra else ''),0

def rendered_message(msg,typ,des,sender,row,book,issue):
    """Keep legacy enhancement comparisons identical to the writer's display fields."""
    who,text,err=render(msg,typ,des,sender,row,book,issue)
    who=clean(who)
    text=text.replace('\r\n','\n').replace('\r','\n')
    label=re.sub(r' \([a-zA-Z0-9_.@-]{2,128}\)$','',who) if row['kind']=='group' else who
    return who,label,text,err

def preview_messages(row,sources):
    """Only an explicitly selected chat, with no attachment lookup or output files."""
    messages=[]
    for stamp,_,body,typ,des,sender in ordered_messages(sources,recent=6):
        control.check()
        msg,issue,_=decode_body(body)
        _,label,text,_=rendered_message(msg,typ,des,sender,row,sources[0][3],issue)
        messages.append(dict(time=short_time(stamp),who=label,text=text[:240]+('…' if len(text)>240 else '')))
    return messages

RESOURCE=Path(__file__).resolve().parent
BUNDLED=RESOURCE.name=='Resources' and RESOURCE.parent.name=='Contents'
HELPERS=RESOURCE.parent/'MacOS' if BUNDLED else RESOURCE
SILK=HELPERS/'WeChatSilk'
MEDIA={'img':'image','video':'video','audio':'audio','opendata':'file'}
MEDIA_CODES={3:'image',34:'audio',43:'video',47:'sticker',49:'file',62:'video'}
FILE_TYPES=set('txt csv pdf doc docx xls xlsx ppt pptx pages numbers key rtf md epub zip tar gz bz2 7z rar jpg jpeg png gif heic webp wav mp4 mp3 m4a mov amr avi mkv'.split())
SHOW={'image':set('jpg jpeg png gif webp bmp avif'.split()), 'audio':set('mp3 wav m4a ogg flac'.split()), 'video':{'mp4','webm'}}
DIGEST=re.compile(r'^[a-fA-F0-9]{32}$')
MEDIANAME=re.compile(r'([0-9]{1,19})\.([a-zA-Z0-9_-]{1,32})$')
# Browsing and exporting must probe the same candidates, including originals
# that the offline reader can only offer as files.
PRIORITY={'image':'pic_hd pic_orig pic_original pic jpg jpeg png gif webp heic pic_thum pic_thumb',
          'video':'mp4 video mov m4v webm video_hd mp4_hd video_orig video_original 3gp 3gpp',
          'poster':'video_thum video_thumb jpg jpeg',
          'audio':'aud silk amr mp3 m4a aac wav ogg caf flac'}
PREVIEWS={'pic_thum','pic_thumb'}
CHUNK_SIZE=600

def inventory(root,raw,selected,kinds,manifest,raw_parent):
    """Match only the selected account, session and numbered local media paths."""
    contents={s:{} for s in selected}
    if not kinds:return contents
    log('正在匹配所选会话的媒体文件')
    scanned=0
    def add(sid,kind,name,ref):
        m=MEDIANAME.fullmatch(name)
        if not m:return
        local,ext=int(m[1]),m[2].lower()
        if not local:return
        if kind=='file' and ext in PREVIEWS|{'video_thum','video_thumb'}:return
        bucket=contents[sid].setdefault((kind,local),{})
        if ext in bucket and bucket[ext]!=ref:bucket[ext]=None
        else:bucket[ext]=ref
    if raw:
        # Never traverse above the user-selected folder.
        if raw_parent!=root.parent:return contents
        for folder in ('Img','Audio','Video','OpenData'):
            area=raw_parent/folder
            kind=MEDIA[folder.lower()]
            if kind not in kinds or area.is_symlink() or not area.is_dir():continue
            for sid in selected:
                src=area/sid.split('.')[1]
                if src.is_symlink() or not src.is_dir():continue
                for p in src.iterdir():
                    control.check()
                    scanned+=1
                    if scanned%256==0 and control.progress_due():
                        log(f"正在匹配媒体 · 已检查 {scanned:,} 个文件")
                    if file_ok(p):add(sid,kind,p.name,p)
        return contents
    pred=' OR '.join('relativePath LIKE ?' for _ in kinds)
    args=list(WXDOMAIN)+['%/'+d+'/%' for d,k in MEDIA.items() if k in kinds]
    tags={}
    with contextlib.closing(ro(*manifest)) as c:
        for fid,rel,domain in c.execute('SELECT fileID,relativePath,domain FROM Files WHERE domain IN (?,?) AND ('+pred+')',args):
            scanned+=1
            if scanned%256==0 and control.progress_due():
                log(f"正在匹配媒体 · 已检查 {scanned:,} 条记录")
            if not all(isinstance(x,str) for x in (fid,rel,domain)):continue
            pair=rel.rsplit('/',3)
            if len(pair)!=4:continue
            base,folder,digest,name=pair
            kind=MEDIA.get(folder.lower())
            if kind not in kinds or not DIGEST.fullmatch(digest):continue
            acct=domain+'/'+base
            tag=tags.get(acct)
            if not tag:tag=tags[acct]=hashlib.sha256(acct.encode()).hexdigest()[:12]
            sid=tag+'.'+digest.lower()
            if sid in contents:add(sid,kind,name,fid)
    return contents

def duplicates(sources,kinds,assets):
    # Do not guess when two messages of the same kind share a local ID.
    seen=set()
    dup=set()
    allowed=','.join(str(code) for code,k in MEDIA_CODES.items() if k in kinds)
    if not allowed:return dup
    for db,t,f,book in sources:
        if f['local']=='0':continue
        # A shared link or quoted reply (also type 49) cannot be a second copy
        # of an attachment in a different shard. Treat unknown subtypes cautiously.
        body='CASE WHEN ({kind}&65535)=49 THEN {content} END' if 'file' in kinds else 'NULL'
        sql='SELECT {local},{kind},'+body+' FROM '+quoted(t)+' WHERE ({kind}&65535) IN ('+allowed+')'
        for i,(local,typ,payload) in enumerate(db.execute(sql.format(**f)),1):
            if i%256==0:
                control.check()
                if control.progress_due():log(f"正在核对媒体编号 · 已检查 {i:,} 条记录")
            kind=MEDIA_CODES.get(num(typ)&65535)
            key=kind,num(local)
            if key not in assets:continue
            if kind=='file':
                msg,issue,_=decode_body(payload)
                if not issue and media_type(num(typ),msg)!='file' and (
                        '<refermsg' in msg.lower() or read_part(msg,'type') in {'5','19','33','36','57','2000','2001'}):
                    continue
            if key in seen:dup.add(key)
            else:seen.add(key)
    return dup

def media_type(typ,msg):
    code=typ&0xffff
    if code==49:
        value=string(msg)
        if '<refermsg' in value.lower():return 'other'
        if typ>>16==6 or read_part(value,'type')=='6':return 'file'
    return {1:'text',3:'image',34:'audio',43:'video',62:'video',10000:'system',10002:'system'}.get(code,'other')

def export_kind(typ,msg,stickers):
    """Shared with enhancement when verifying archives filtered to media only."""
    return 'sticker' if stickers and typ & 65535 == 47 else media_type(typ,msg)

def matching_media_chats(rows,library,kinds):
    """Find the first matching message per chat before creating any output.

    Only type 49 needs its body to distinguish attachments from links and replies.
    Never discard a message just because the backup lacks its media file.
    """
    codes=','.join(str(code) for code,kind in MEDIA_CODES.items() if kind in kinds)
    def has_match(sources):
        for db,table,fields,_ in sources:
            sql=('SELECT {kind}, CASE WHEN ({kind}&65535)=49 THEN {content} END '
                 'FROM '+quoted(table)+' WHERE ({kind}&65535) IN ('+codes+')')
            for raw_type,body in db.execute(sql.format(**fields)):
                control.check()
                typ=num(raw_type)
                if typ & 65535 == 49:
                    msg,_,_=decode_body(body)
                    if media_type(typ,msg)=='file':return True
                elif MEDIA_CODES.get(typ & 65535) in kinds:return True
        return False
    matches=[]
    for i,row in enumerate(rows,1):
        control.check()
        if i==1 or control.progress_due():
            log(f"正在查找所选消息类型 · 会话 {i}/{len(rows)}")
        if has_match(library[row['id']]):matches.append(row)
    if not matches:
        raise Problem('所选会话中没有找到这些类型的消息，未创建导出文件夹。请勾选「文字」或选择其他会话。')
    return matches

def available(root,assets,order):
    for ext in order:
        ref=assets.get(ext)
        if not ref:continue
        try:
            p=ref if isinstance(ref,Path) else physical(root,ref)
            if p and p.stat().st_size and file_ok(p):
                with p.open('rb') as f:head=f.read(4096)
                if head:yield ext,p,head
        except (FileNotFoundError,PermissionError):continue

def save_copy(src,dst):
    before=src.lstat()
    guard(dst.parent,before.st_size)
    partial=dst.with_name(dst.name+'.partial')
    copy_bytes(src,partial,before)
    naming._rename_exclusive(partial,dst)
    return dst

def media_duration(kind,msg):
    if kind not in ('audio','video'):return None
    pat='voicelength' if kind=='audio' else 'playlength'
    match=re.search(r'\b'+pat+r'\s*=\s*["\x27]?(\d{1,9})', string(msg),re.I)
    if match:return int(match[1])/(1000 if kind=='audio' else 1)

def save_media(root,out,stem,assets,m,msg,*,ordinal=None):
    kind=m['k']
    def rel(path):return path.relative_to(out).as_posix()
    def target(ext,extra='',thumb=False):
        if ordinal is None:
            return output_subfolder(out,'media',stem.parent.name)/(stem.name+extra+'.'+ext)
        role={'-poster':'poster','-original':'raw'}.get(extra,kind)
        parent=output_subfolder(out,*naming.SINGLE.area(None,role))
        title=m.get('name','')
        if title.casefold().endswith('.'+ext):
            title=title[:-(len(ext)+1)]
        label=naming.media_stem(m['t'],ordinal,'poster' if role=='poster' else kind,
                                title=title,duration=m.get('duration'),thumb=thumb)
        return parent/(label+'.'+ext)
    def copy(src,ext,extra='',thumb=False):
        return rel(save_copy(src,target(ext,extra,thumb)))
    def preview(src,head,role,extra='',thumb=False):
        if ordinal is None:
            output_subfolder(out,'media',stem.parent.name)
            return decode_preview(src,head,role,stem.with_name(stem.name+extra))
        # Conversion is private to this new export. Create a destination
        # category only when an actual file is ready to be published.
        ext,view=decode_preview(src,head,role,out/('.preview-'+str(ordinal)+extra))
        if view:
            dest=target(view.suffix[1:],extra,thumb)
            naming._rename_exclusive(view,dest)
            view=dest
        return ext,view
    def path_info(path):
        m.update(src=path,size=(out/path).stat().st_size)
    duration=media_duration(kind,msg)
    if duration is not None:m['duration']=duration
    if kind=='file':
        xml=string(msg)
        title=leaf(read_part(xml,'title') or '附件')
        ext=read_part(xml,'fileext').lower().strip(' .') or Path(title).suffix[1:].lower()
        m['name']=title
        for key,src,_ in available(root,assets,dict.fromkeys([ext,'dat'])):
            use=ext if ext in FILE_TYPES else 'bin'
            if Path(title).suffix[1:].lower() not in FILE_TYPES:m['name']=title+'.'+use
            path_info(copy(src,use))
            return
    elif kind in SHOW:
        if kind=='video':
            for _,src,head in available(root,assets,PRIORITY['poster'].split()):
                ext,view=preview(src,head,'image','-poster')
                if view:m['poster']=rel(view)
                elif ext in SHOW['image']:m['poster']=copy(src,ext,'-poster')
                if 'poster' in m:break
        for key,src,head in available(root,assets,PRIORITY[kind].split()):
            ext,view=preview(src,head,kind,thumb=key in PREVIEWS)
            if view:
                if 'raw' not in m:m['raw']=copy(src,ext,'-original')
                path_info(rel(view))
            elif ext in SHOW[kind]:path_info(copy(src,ext,thumb=key in PREVIEWS))
            else:
                if 'raw' not in m:m['raw']=copy(src,ext,'-original')
                continue
            if key in PREVIEWS:m['thumb']=True
            return
    if 'raw' in m:m.update(playable=False,missing='格式暂不支持，已保留原件')
    elif 'poster' in m:m['missing']='备份中只找到视频封面'
    else:m['missing']='备份中未找到可读取的文件'

def js_data(value):
    return (json.dumps(value,ensure_ascii=False,separators=(',',':'))
            .replace('<','\\u003c').replace('>','\\u003e').replace('\u2028','\\u2028').replace('\u2029','\\u2029'))

def check_chunk_size(size):
    if size>integrity.MAX_CHUNK:
        raise Problem('部分消息过长，无法生成可校验的网页。请改为仅导出 TXT。')

def emit_js(path,text):
    data=text.encode('utf-8') if isinstance(text,str) else text
    if path.name=='index.js' and len(data)>naming._INDEX_LIMIT:
        raise Problem('网页会话列表过大。请分批选择会话导出，或仅导出 TXT。')
    if path.name!='index.js':check_chunk_size(len(data))
    guard(path.parent,len(data))
    with path.open('xb') as f:f.write(data)

def emit_chunk(folder,sid,idx,items):
    # Bound the escaped UTF-8 size, not just the number of messages. Keep the
    # v2 fixed 600-row boundaries so readers and maintenance tools agree.
    data=bytearray('window.WXChunk('+js_data(sid)+','+str(idx)+',[','utf-8')
    for i,m in enumerate(items):
        if i:data.extend(b',')
        data.extend(js_data(m).encode('utf-8'))
        check_chunk_size(len(data))
    data.extend(b']);\n')
    emit_js(folder/(str(idx)+'.js'),data)
    items.clear()
    return idx+1


# Concatenated with the Python 3.9 backend. It supplies SILK, guard and Problem.
import os as _preview_os
import subprocess as _preview_process
import tempfile as _preview_temp
import wave as _preview_wave
from pathlib import Path as _PreviewPath


def _preview_format(head, kind):
    if head.startswith((b'\x02#!SILK_V3', b'#!SILK_V3')):
        return 'silk'
    if head.startswith((b'#!AMR\n', b'#!AMR-WB\n')):
        return 'amr'
    if head[:4].lower() == b'wxgf':
        return 'wxgf'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if head.startswith((b'GIF87a', b'GIF89a')):
        return 'gif'
    if head.startswith((b'II*\x00', b'MM\x00*')):
        return 'tif'
    if head.startswith(b'BM') and len(head) >= 14:
        return 'bmp'
    if head[:4] in (b'RIFF', b'RF64'):
        return {b'WAVE': 'wav', b'WEBP': 'webp', b'AVI ': 'avi'}.get(head[8:12], 'bin')
    if head[4:8] == b'ftyp' and len(head) >= 12:
        major = head[8:12]
        # Read compatible brands only inside ftyp, skipping the minor version.
        end = min(len(head), int.from_bytes(head[:4], 'big'))
        brands = {major} | {head[i:i+4] for i in range(16, end - 3, 4)}
        if brands.intersection((b'avif', b'avis')):
            return 'avif'
        if brands.intersection((b'heic', b'heix', b'hevc', b'hevx', b'heim',
                                b'heis', b'hevm', b'hevs', b'mif1', b'msf1')):
            return 'heic'
        if major == b'qt  ':
            return 'mov'
        if major.startswith((b'3gp', b'3g2')):
            return '3gp'
        if major in (b'M4A ', b'M4B ', b'M4P '):
            return 'm4a'
        if major.startswith((b'iso', b'mp4', b'avc', b'M4V', b'dash', b'MSNV')) or (
                brands.intersection((b'isom', b'mp41', b'mp42'))):
            return 'm4a' if kind == 'audio' else 'mp4'
        return 'bin'
    if head.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm' if b'webm' in head[:256] else 'mkv'
    if head.startswith(b'OggS'):
        return 'ogg'
    if head.startswith(b'fLaC'):
        return 'flac'
    if head.startswith(b'caff'):
        return 'caf'
    if head.startswith(b'ID3'):
        return 'mp3'
    if len(head) >= 4 and head[0] == 0xff and head[1] & 0xe0 == 0xe0:
        if head[1] & 0xf6 == 0xf0:
            return 'aac'
        if head[1] & 6 == 2 and head[1] & 0x18 != 8 and head[2] & 0x0c != 0x0c:
            return 'mp3'
    return 'bin'


def _preview_run(command, *, data=None, timeout=30, stdout=_preview_process.PIPE, input_file=None):
    """Allow a stop while a converter is reading or writing a pipe."""
    control.check()
    stdin = input_file if input_file is not None else (
        _preview_process.PIPE if data is not None else _preview_process.DEVNULL)
    with _preview_process.Popen(command, stdin=stdin, stdout=stdout,
                                stderr=_preview_process.DEVNULL) as process:
        work = None
        try:
            if control.conversions is None:
                result, _ = process.communicate(data, timeout=timeout)
            else:
                started = time.monotonic()
                work = control.conversions.submit(process.communicate, data, timeout=timeout)
                while not work.done():
                    control.check()
                    elapsed = int(time.monotonic()-started)
                    if elapsed >= 2 and control.progress_due():
                        log(f"正在转换媒体预览 · 当前文件已用 {elapsed} 秒")
                    concurrent.futures.wait([work], timeout=0.1)
                result, _ = work.result()
        except BaseException:
            process.kill()
            if work is not None:
                concurrent.futures.wait([work])
            raise
        if process.returncode:
            raise _preview_process.CalledProcessError(process.returncode, command)
        return result


def _preview_ffmpeg(src, ext):
    # No autodetection of playlists or external URLs. Only pipe I/O is enabled.
    if BUNDLED:
        tool = HELPERS/'WeChatMedia'
        binary = str(tool) if file_ok(tool) and _preview_os.access(tool,_preview_os.X_OK) else None
    else:
        binary = next((p for p in ('/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg')
                       if _preview_os.access(p, _preview_os.X_OK)), None)
    if not binary:
        return None
    audio = ext in ('amr','ogg')
    limit = (4 if audio else 64) * 1024 * 1024
    if isinstance(src, bytes):
        data = src
    else:
        with src.open('rb') as stream:
            data = stream.read(limit + 1)
    if len(data) > limit:
        return None
    if audio:
        fmt = ext
        # Match the SILK decoder's PCM. The caller writes a real WAV header
        # once the length is known, including for in-memory AVFoundation use.
        output = ['-map', '0:a:0', '-vn', '-t', '600', '-ac', '1', '-ar', '24000',
                  '-c:a', 'pcm_s16le', '-f', 's16le']
    else:
        start = data.find(b'\x00\x00\x00\x01\x40\x01')
        if start < 0:
            return None
        data = data[start:]
        fmt = 'hevc'
        output = ['-map', '0:v:0', '-frames:v', '1', '-an', '-c:v', 'mjpeg',
                  '-threads', '1', '-q:v', '3', '-f', 'image2pipe']
    command = [binary, '-nostdin', '-hide_banner', '-loglevel', 'error',
               '-protocol_whitelist', 'pipe', '-threads', '1', '-f', fmt, '-i',
               'pipe:0', '-map_metadata', '-1', '-protocol_whitelist', 'pipe']
    encoded = _preview_run(command + output + ['pipe:1'], data=data)
    if audio:
        return encoded if encoded and not len(encoded)%2 and len(encoded)<=24000*2*600 else None
    return encoded if _preview_format(encoded[:32], 'image') == 'jpg' else None


def decode_preview(src, head, kind, stem):
    """Return the source extension and a successfully rendered preview, if any."""
    ext = _preview_format(head, kind)
    suffix = {('audio','silk'): '.wav', ('audio','amr'): '.wav', ('audio','ogg'): '.wav',
              ('image','heic'): '.jpg', ('image','wxgf'): '.jpg'}.get((kind,ext))
    if not suffix:
        return ext, None
    dst = stem.with_suffix(suffix)
    if dst == src:
        return ext, None
    try:
        raw = None
        if ext == 'silk':
            raw = _preview_run([str(SILK), str(src)])
            if not raw or len(raw) % 2 or len(raw) > 24000 * 2 * 600:
                return ext, None
        elif ext in ('amr', 'ogg', 'wxgf'):
            raw = _preview_ffmpeg(src, ext)
            if not raw:
                return ext, None
        else:
            # sips -Z also enlarges smaller images. Only request it for large inputs.
            info = _preview_run(['/usr/bin/sips', '-g', 'pixelWidth', '-g',
                                 'pixelHeight', str(src)], timeout=15)
            dims = [int(line.split()[-1]) for line in info.splitlines()
                    if line.strip().startswith((b'pixelWidth:', b'pixelHeight:'))
                    and line.split()[-1].isdigit()]
            if len(dims) != 2 or min(dims) <= 0:
                return ext, None
            edge = min(4096, max(dims))
        # Reserve output space before opening a file. sips writes directly to disk.
        more = len(raw) if raw is not None else edge * edge * 4
        guard(stem.parent, more + 4096)
        with _preview_temp.TemporaryDirectory(dir=str(stem.parent), prefix='.preview-') as work:
            tmp = _PreviewPath(work) / dst.name
            if ext == 'heic':
                # sips can return success with only EXIF metadata. In that case
                # force a fresh rasterization at a slightly smaller size.
                for size in (edge, edge - 1):
                    if size <= 0:
                        return ext, None
                    _preview_run(['/usr/bin/sips', '-s', 'format', 'jpeg', '-s',
                                  'formatOptions', '90', '-Z', str(size), str(src),
                                  '--out', str(tmp)], stdout=_preview_process.DEVNULL)
                    with tmp.open('rb') as check_file:
                        if check_file.read(3) == b'\xff\xd8\xff':
                            check_file.seek(-2, 2)
                            if check_file.read(2) == b'\xff\xd9':
                                break
                    tmp.unlink()
                else:
                    return ext, None
            elif ext in ('silk','amr','ogg'):
                with _preview_wave.open(str(tmp), 'wb') as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(24000)
                    wav.writeframes(raw)
            else:
                tmp.write_bytes(raw)
            guard(stem.parent)
            naming._rename_exclusive(tmp, dst)
        return ext, dst
    except (Problem, FileExistsError):
        raise
    except (OSError, _preview_process.SubprocessError, _preview_wave.Error) as err:
        if getattr(err,'errno',None) in (errno.ENOSPC,errno.EDQUOT):
            raise LowSpace("保存媒体预览时磁盘空间不足，请释放空间后重新导出。") from None
        # Surface an exhausted volume even if the encoder noticed it first.
        guard(stem.parent)
        return ext, None




def flush_transcript(out,stream,buffer):
    # Reserve actual UTF-8 bytes before each bounded batch, including the header
    # and the final (often very small) chat. Do not charge already written bytes.
    if not buffer:return
    guard(out,len(buffer))
    stream.write(buffer)
    stream.flush()
    buffer.clear()

def write_reader(out,layout):
    template=RESOURCE/'index.html'
    if layout is naming.CLASSIC:
        return save_copy(template,out/layout.entry)
    data=layout.reader(template)
    guard(out,len(data))
    with (out/layout.entry).open('xb') as stream:
        stream.write(data)

def export(rows,library,parent,warnings,root,raw,manifest,source,formats,parts,issues,accounts=None,avatars=False,stickers=False,snapshot=None,layout_mode='auto'):
    parent=Path(parent).expanduser().resolve()
    if not parent.is_dir():raise Problem("请选择一个存在且可写的输出文件夹。")
    guard(parent)
    webpage='html' in formats
    txt='txt' in formats
    template=RESOURCE/'index.html'
    if webpage and (not file_ok(template) or not template.stat().st_size):
        raise Problem("离线网页模板缺失或为空。请重新打开完整的应用，或改为仅导出 TXT。")
    kinds=parts-{'text'}
    requested_chats=len(rows)
    # Decide before media filtering: a batch remains a batch even if all but
    # one conversation are skipped because they have no matching messages.
    batch=requested_chats>1 and layout_mode=='auto'
    layout=naming.SINGLE if layout_mode=='auto' else naming.CLASSIC
    media_filter=None
    if 'text' not in parts:
        media_filter=kinds | ({'sticker'} if stickers else set())
        rows=matching_media_chats(rows,library,media_filter)
    database_only=raw and root==source
    if database_only and (kinds or stickers or (avatars and webpage)):
        warnings.append("只选择了微信数据库文件夹，未读取其他位置的媒体和头像。要包含这些文件，请选择完整的本机备份。")
    media=inventory(root,raw,[r['id'] for r in rows],kinds,manifest,source)
    visual=sibling('local_assets').LocalAssets(globals(),root,raw,manifest,source,accounts or {},
            {r['id'].split('.')[0] for r in rows},avatars and webpage,stickers) if avatars or stickers else None
    if visual:visual.layout=layout
    marker_text='导出尚未完成，请勿删除备份。'.encode('utf-8')
    parent=check_destination(parent,source,root)
    guard(parent,len(marker_text))
    started=datetime.datetime.now()
    if batch:
        hints=naming.account_hints(rows)
        archive=naming.make_batch(parent,len(rows),started)
    else:
        archive=naming.make_folder(parent,[r['name'] for r in rows],started,single_kind=rows[0]['kind'] if layout.single else None)
    used_names=naming.FilenameReservations()
    marker=archive/'未完成.partial'
    with marker.open('xb') as note:note.write(marker_text)
    if control.stream is not None:
        control.output=str(archive)
    if batch:output_subfolder(archive,naming.BATCH.data)
    elif layout.single:output_subfolder(archive,layout.data)
    reasons=collections.Counter()
    total=bad=stored=missing=thumbs=unsupported=excluded=poster_only=0
    catalog=[]
    salt=os.urandom(16).hex() if webpage else None
    children=[]
    def finish_chat_folder(out, chats, unreadable, absent):
        data=None
        if webpage:
            chats.sort(key=lambda r:-r['latest'])
            data=dict(version=2,quotesVersion=1,integrityVersion=1,sourceSalt=salt,
                      sourceIssues=issues,unreadable=unreadable,missing=absent,
                      created=started.strftime('%Y-%m-%d %H:%M'),chats=chats)
            if media_filter:data['mediaFilter']=sorted(media_filter)
            if layout.single:data['layout']='single'
        summary=dict(version=1,html=webpage,txt=txt,chats=len(chats),messages=sum(c['count'] for c in chats),
                     unreadable=unreadable,missing=absent,sourceIssues=issues)
        first=(children[0][0] if children else out) if batch else None
        batch_archive.publish(out,data,summary,globals(),first)
        return out,data,summary

    for ix,row in enumerate(rows,1):
        guard(archive,len(marker_text) if batch else 0)
        if ix==1 or ix==len(rows) or control.progress_due():
            log(f"正在导出 {ix}/{len(rows)} · 已完成 {total:,} 条消息、{stored:,} 个媒体或附件")
        out=archive
        if batch:
            out=naming.make_child(archive,row,used_names,hints.get(row['id'],''))
            with (out/integrity.MARKER).open('xb') as note:note.write(marker_text)
            output_subfolder(out,layout.data)
            if visual:visual.begin_folder()
        previous_missing=missing
        sid=row['id']
        source_digest=integrity.SourceDigest(salt,sid) if webpage else None
        if txt:
            name=naming.single_transcript(row['name'],webpage) if layout.single else naming.txt_name(row['name'],used_names)
            pending=out/('.'+name+'.partial')
        folder=out/layout.data/sid
        sources=library[sid]
        book=sources[0][3]
        assets=media.pop(sid)
        member_numbers={}
        if webpage:output_subfolder(out,layout.data,sid)
        page=[]
        saved=seen=errors=chunks=latest=page_chars=0
        preview=''
        try:
            dup=duplicates(sources,kinds,assets) if assets else set()
            it=ordered_messages(sources)
            with (pending.open('xb') if txt else contextlib.nullcontext()) as fh:
                if fh:
                    transcript=bytearray(f"会话  {row['name']}\n标识  {row['user']}\n账号  {row['account']}\n电脑本地时间\n\n",'utf-8')
                for stamp,local,msg,typ,des,sender in it:
                    control.check()
                    seen+=1
                    if (seen%256==0 or typ&65535 in MEDIA_CODES) and control.progress_due():
                        log(f"正在导出 {ix}/{len(rows)} · 当前会话第 {seen:,}/{row['count']:,} 条消息")
                    if media_filter and MEDIA_CODES.get(typ&65535) not in media_filter:continue
                    body=msg
                    msg,issue,_=decode_body(msg)
                    k=export_kind(typ,msg,stickers)
                    if media_filter and k not in media_filter:continue
                    if source_digest:source_digest.add(stamp,local,body,typ,des,sender)
                    who,label,text,err=rendered_message(msg,typ,des,sender,row,book,issue)
                    if issue:reasons[issue]+=1
                    direction=message_direction(des,sender)
                    me=direction==0 and k!='system'
                    m=dict(t=stamp,who=label,me=me,k=k,text=text)
                    # Numbers only identify senders within this one chat. Never
                    # join by nickname, and do not export a new raw identifier.
                    if webpage and direction==1 and k!='system' and row['kind'] in ('group','unknown'):
                        author=None if issue else member_prefix(msg,row['kind']=='group',book)
                        m['member']=member_numbers.setdefault(author[1],len(member_numbers)+1) if author else 0
                    if issue:m['issue']=issue
                    quote=quotes.structured(text,k)
                    if quote:m['quote']=quote
                    if visual:visual.message(out,row,m,msg,typ)
                    if k=='sticker':
                        if database_only:m['missing']='只选择了数据库，未读取表情原图'
                        if m.get('src'):text+='  文件 '+m['src']
                        elif m.get('missing'):text+='  ['+m['missing']+']'
                    elif k in kinds:
                        stem=out/'media'/sid/f"{seen:08d}"
                        choices={} if (k,local) in dup else assets.get((k,local),{})
                        save_media(root,out,stem,choices,m,msg,ordinal=seen if layout.single else None)
                        if database_only:m['missing']='只选择了数据库，未读取媒体文件'
                        elif (k,local) in dup:m['missing']='消息编号重复，无法确定对应文件'
                        if m.get('src') or m.get('raw'):stored+=1
                        elif m.get('missing'):
                            missing+=1
                            if m.get('poster'):poster_only+=1
                        if m.get('thumb'):thumbs+=1
                        if m.get('playable') is False:unsupported+=1
                        if k=='file' and m.get('name') and not issue:
                            m['text']=m['name']
                            text='[文件] '+m['name']
                        elif k=='video' and not issue:m['text']='[视频]'
                        if m.get('thumb'):text+='  [仅缩略图]'
                        if 'missing' in m:text+='  ['+m['missing']+']'
                        for key,desc in [('src','文件'),('poster','封面'),('raw','原件')]:
                            if key in m:text+='  '+desc+' '+m[key]
                    elif k in MEDIA.values() or typ&65535==47:
                        excluded+=1
                        if typ&65535==47:m['k']='sticker'
                        m['missing']='未勾选此类文件'
                        text+='  ['+m['missing']+']'
                        if k=='file':
                            m['name']=leaf(read_part(string(msg),'title') or '附件')
                            if not issue:m['text']=m['name']
                    if fh:
                        transcript.extend(f"[{short_time(stamp)}] {who}  {text}\n".encode('utf-8'))
                        if len(transcript)>=256*1024:flush_transcript(out,fh,transcript)
                    if webpage:
                        page_chars+=len(m['text'])
                        check_chunk_size(page_chars)
                        page.append(m)
                        if len(page)==CHUNK_SIZE:
                            chunks=emit_chunk(folder,sid,chunks,page)
                            page_chars=0
                    latest=stamp
                    preview=clean(m['text'][:160],85)
                    saved+=1
                    errors+=err
                if not saved or seen!=row['count']:raise Problem('备份在读取时发生变化，已停止导出。请重新读取会话。')
                if fh:flush_transcript(out,fh,transcript)
            if webpage and page:chunks=emit_chunk(folder,sid,chunks,page)
            if txt:naming._rename_exclusive(pending,out/name)
            catalog.append(dict(row,count=saved,chunks=chunks,latest=latest,preview=preview))
            # The reader may localize generated media labels, but never a
            # typed caption or an attachment whose name happens to match.
            if webpage and preview.startswith('[') and m['k'] not in ('text','file','system'):
                catalog[-1]['previewKind']=m['k']
            if webpage and m.get('issue'):catalog[-1]['previewIssue']=True
            if source_digest:catalog[-1]['sourceDigest']=source_digest.value()
            if visual:visual.chat(out,catalog[-1])
            total+=saved
            bad+=errors
            if batch:
                children.append(finish_chat_folder(out,[catalog[-1]],errors,missing-previous_missing))
                control.check()
                (out/integrity.MARKER).unlink()
        except sqlite3.Error:
            control.check()
            raise Problem(f"第 {ix} 个会话读取失败。已保留此前导出的文件，本次导出标记为未完成。")
    if not catalog:raise Problem('所选会话中没有匹配的消息。可以勾选文字，或选其他会话再试。')
    if bad:warnings.append(f"{bad} 条记录的正文未能解码。"+"、".join(f"{k} {v} 条" for k,v in reasons.most_common(8)))
    if thumbs:warnings.append(f"{thumbs} 张图片只能用缩略图预览。")
    if unsupported:warnings.append(f"{unsupported} 个文件无法直接预览或播放，已保留原件。")
    if missing:
        detail=f"其中 {poster_only} 条视频仅找到封面。" if poster_only else ""
        warnings.append(f"{missing} 条所选媒体或附件缺失或无法匹配。"+detail)
    sticker_missing=visual.total-visual.matched if visual else 0
    if sticker_missing:warnings.append(f"{sticker_missing} 条表情包未找到匹配的原图，已保留文字说明。")
    if excluded:warnings.append("未勾选的媒体和附件仅保留消息说明。")
    if len(catalog)<requested_chats:warnings.append(f"有 {requested_chats-len(catalog)} 个会话没有选中的消息类型，未生成空文件。")
    if snapshot:snapshot.validate()
    if batch:
        log("正在整理各个聊天的文件夹…")
        batch_archive.finish(archive,children,globals())
    else:
        finish_chat_folder(archive,catalog,bad,missing)
    # Last cancellation point. Once the marker is removed, report success.
    if snapshot:snapshot.validate()
    control.check()
    marker.unlink()
    control.output=None
    return dict(output=str(archive),singleLayout=layout.single and not batch,batchLayout=batch,chats=len(catalog),messages=total,unreadable=bad,media=stored,missing=missing,excluded=excluded,
                requestedChats=requested_chats,posterOnly=poster_only,matchedStickers=visual.matched if visual else 0,
                stickerMissing=sticker_missing,avatarMissing=visual.sessions-visual.contacts if visual and visual.avatars else 0,
                dictionaryNeeded=reasons[NEEDS_DICTIONARY_5],
                thumbnails=thumbs,unsupported=unsupported,html=webpage,assetNote=visual.note() if visual else "",warnings=list(dict.fromkeys(warnings))[:20])


def run():
    ap=argparse.ArgumentParser(description='微信聊天导出（WeChatExport）从本机未加密的 iPhone 备份中按会话导出离线网页、TXT 和本地媒体。')
    actions=['backups','destination','index','preview','browse','list','export','diagnose','dictionary','verify']
    help_actions='backups 列出本机备份，destination 检查保存位置，index 输出 JSON，preview 预览最近消息，browse 浏览单个聊天，list 显示会话，export 导出，diagnose 检查消息正文，dictionary 查看或导入字典，verify 只读检查导出文件'
    # The legacy tools stay available to maintainers running the source CLI.
    if not BUNDLED:
        actions.extend(('rename','repair','upgrade','enhance'))
        help_actions+='，rename 仅改旧归档外层名称，repair 修复引用，upgrade 生成新版搜索网页副本，enhance 生成本地增强副本'
    ap.add_argument('action',choices=actions,help=help_actions)
    ap.add_argument('--source',default=str(DEFAULT),help='设备备份、Backup 根目录，或单独保存的微信 DB 文件夹')
    ap.add_argument('--output',default=str(Path.home()/'Downloads'),help="已存在的父目录，每次新建独立子目录")
    ap.add_argument('--search',help='仅用于 list，查找联系人或群名、微信号和备注')
    group=ap.add_mutually_exclusive_group()
    group.add_argument('--id',action='append',help='导出的会话 ID，可重复指定。未指定选项时由标准输入提供 JSON ID 数组')
    group.add_argument('--all',action='store_true',help='明确导出全部账号的全部会话')
    ap.add_argument('--formats',default='txt',help='导出格式，用英文逗号分隔 html,txt')
    ap.add_argument('--layout',choices=['auto','classic'],default='auto',help='auto 每个聊天独立保存，多个聊天另建汇总网页（选择 HTML 时）。classic 使用旧目录结构。')
    ap.add_argument('--include',default='text',help='消息及附件类型，用英文逗号分隔 text,image,audio,video,file')
    ap.add_argument('--dictionary',help='从本机微信 IPA、MsgDict.zstd 或已解压字典导入，经校验后缓存在本机')
    ap.add_argument('--folder',action='append',help='选择要检查的整个导出文件夹。' if BUNDLED else '选择归档文件夹。校验仅接收一份，维护操作可重复传入')
    ap.add_argument('--avatars',action='store_true',help='仅从本地备份匹配网页头像')
    ap.add_argument('--stickers',action='store_true',help='按内容校验值匹配本地表情包')
    ap.add_argument('--cancel-on-eof',action='store_true',help=argparse.SUPPRESS)
    ap.add_argument('--source-token',help=argparse.SUPPRESS)
    args=ap.parse_args()
    if args.action=='browse' and (args.all or args.id or not args.source_token):
        raise Problem('请先在聊天列表中选择一个聊天进行浏览。')
    control.output=None
    if not args.cancel_on_eof:return run_action(args)
    maintenance=args.action in ('repair','upgrade','enhance','rename')
    if (not maintenance and args.action not in ('index','backups','verify','preview','browse','diagnose','export')) or args.all or args.id:
        raise Problem('此操作不支持停止请求。')
    control.stream=sys.stdin
    control.published=[] if maintenance else None
    try:
        if args.action not in ('preview','browse','diagnose','export'):control.check()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as control.conversions:
            return run_action(args)
    except (ExportCancelled,sqlite3.Error):
        # An interrupted SQLite query raises OperationalError.
        if not control.requested():raise
        if maintenance:return dict(cancelled=True,outputs=control.published)
        return dict(cancelled=True,output=control.output) if control.output else dict(cancelled=True)
    finally:
        control.stream=control.conversions=control.published=None

def run_action(args):
    if args.action=='backups':
        return backup_choices(args.source)
    if args.action=='destination':
        return destination_status(args.output,args.source)
    if args.action=='verify':
        return integrity.verify(args.folder,globals())
    if args.action=='upgrade':
        return sibling('repair_archive').upgrade(args.folder,globals())
    if args.action=='repair':
        return sibling('repair_archive').run(args.folder,globals())
    if args.action=='rename':
        if not args.folder:raise Problem('请先选择要改名的旧导出文件夹。')
        paths=list(dict.fromkeys(args.folder))
        outputs=[]
        for i,path in enumerate(paths,1):
            control.check()
            log(f'正在整理第 {i}/{len(paths)} 份归档的文件夹名称…')
            try:
                check_destination(Path(path).expanduser().parent)
                output=naming.rename_legacy(Path(path),check_stop=control.check)
                outputs.append(str(output))
                control.record_copy(output)
            except (Problem,ValueError,OSError,RecursionError):continue
        count=len(outputs)
        if not count:raise Problem('未更改任何名称。请确认所选目录是完整的旧版网页归档，且所在文件夹可写。')
        msg=f'已按会话改名 {count} 份导出，文件内容未变。'
        if count<len(paths):msg+=f'另有 {len(paths)-count} 份未能改名，请检查完整性和写入权限。'
        return dict(message=msg,outputs=outputs,errors=len(paths)-count)
    if args.dictionary and args.action!='dictionary':raise Problem('请通过 dictionary 命令导入字典。')
    if args.action=='dictionary':
        if not args.dictionary:return decoder.load()
        log('正在核对本机微信字典…')
        try:return decoder.install(Path(args.dictionary).expanduser(),guard)
        except codec.Invalid as exc:raise Problem(str(exc)) from exc
    decoder.load()
    if args.action=='enhance':
        return sibling('enhance_archive').run(args,globals())
    formats=set(args.formats.lower().split(','))
    parts=set() if not args.include and args.stickers else set(args.include.lower().split(','))
    if not formats.issubset({'html','txt'}) or not parts.issubset({'text','image','audio','video','file'}):
        raise Problem('请检查导出格式及内容，至少选一项。')
    if args.search and args.action!='list':raise Problem('请先用 list --search 确认会话，再用 export --id 指定。')
    return read_source(args,formats,parts)

def read_source(args,formats,parts):
    requested=None
    if args.action in {'preview','browse','diagnose','export'} and not args.all:
        if args.id:ids=args.id
        elif sys.stdin.isatty():raise Problem('请先用 list 查看会话，并用 --id 指定要导出的会话，或用 --all 全选。')
        else:
            try:
                payload=(sys.stdin.buffer.readline(LIMIT) if args.cancel_on_eof or args.action=='browse'
                         else sys.stdin.buffer.read(LIMIT))
                control.check()
                ids=json.loads(payload)
            except (ValueError,UnicodeError):raise Problem("请选择会话后再导出。")
        if not isinstance(ids,list) or not ids or not all(isinstance(i,str) and re.fullmatch(r'[a-f0-9]{12}\.[a-f0-9]{32}',i) for i in ids):
            raise Problem("请选择至少一个有效会话。")
        if args.action=='browse' and len(ids)!=1:raise Problem('一次只能查看一个聊天。')
        requested=set(ids)
    if args.action=='preview' and (not requested or len(requested)!=1):
        raise Problem("请只选择一个聊天进行预览。")
    try:
        root,raw=locate(args.source)
    except Problem as exc:
        if args.source_token:raise SourceChanged(str(exc)) from None
        raise
    except (OSError,RuntimeError):
        if args.source_token:raise SourceChanged('备份无法访问，请检查磁盘连接和读取权限后重新选择。') from None
        raise
    if args.action=='export':
        source=Path(args.source).expanduser().resolve()
        dest=check_destination(args.output,source,root)
    warnings=[]
    with contextlib.ExitStack() as stack:
        accounts={}
        snapshot=SourceSnapshot(root,raw,args.source_token)
        rows,library,manifest,issues=index_files(root,raw,stack,warnings,requested,accounts,snapshot)
        coverage=dict(sourceIssues=issues,sourceWarning=integrity.source_warning(issues))
        if args.action=='browse':
            if len(rows)!=1 or rows[0]['id'] not in requested:raise SourceChanged()
            return sibling('chat_browser').serve(globals(),rows[0],library[rows[0]['id']],snapshot,
                root,raw,manifest,Path(args.source).expanduser().resolve(),coverage['sourceWarning'],accounts)
        if args.action=='preview':
            if len(rows)!=1 or rows[0]['id'] not in requested:raise SourceChanged()
            messages=preview_messages(rows[0],library[rows[0]['id']])
            snapshot.validate()
            return dict(messages=messages,**coverage)
        if args.action=='diagnose':
            if requested and {r['id'] for r in rows}!=requested:raise Problem('请重新加载备份后检查。')
            result=diagnose(rows,library,root,raw,manifest)
            snapshot.validate()
            return dict(result,warnings=warnings,**coverage)
        if args.action=='export':
            if requested and {r['id'] for r in rows}!=requested:
                raise Problem('所选部分会话已不在这份备份里，请重新加载后再试。')
            result=export(rows,library,dest,warnings,root,raw,manifest,source,formats,parts,issues,accounts,
                          args.avatars,args.stickers,snapshot=snapshot,layout_mode=args.layout)
            return dict(result,txt='txt' in formats,**coverage)
        if args.action=='list':
            query=(args.search or '').strip().casefold()
            for r in rows:
                if query in ' '.join([r[k] for k in ('name','user','aliases','account')]).casefold():
                    print('\t'.join([r['id'],r['account'],r['name'],r['user'],str(r['count']),short_time(r['latest'])]))
            for w in dict.fromkeys(warnings):log(w)
            return
        return dict(sessions=rows,warnings=list(dict.fromkeys(warnings))[:20],sourceToken=snapshot.token,
                    dictionary=decoder.status(),
                    device=None if raw else describe_device(root),
                    databaseOnly=raw and root==Path(args.source).expanduser().resolve(),**coverage)

if __name__=='__main__':
    os.umask(0o077)
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8',errors='replace')
    code=0
    try:response=run()
    except Exception as e:
        code=1
        if isinstance(e,Problem):error=str(e)
        elif isinstance(e,PermissionError):error="没有权限读取或保存文件。请重新选择备份，或把保存位置换到可写入的本机文件夹。"
        elif isinstance(e,sqlite3.Error):error="系统无法读取该 SQLite 数据库，可能是备份未完成、已加密或格式不受支持。"
        elif isinstance(e,OSError) and e.errno==28:error="存储空间不足，已停止导出。"
        elif isinstance(e,OSError):error=f"无法读取或保存文件，请检查位置和权限（系统错误 {e.errno}）。"
        else:error='操作没有完成。请检查所选文件是否完整，再试一次。'
        response={'error':error}
        if isinstance(e,SourceChanged):response['sourceChanged']=True
        if control.output:response['partialOutput']=control.output
    if response is not None:print(json.dumps(response,ensure_ascii=False))
    sys.exit(code)

