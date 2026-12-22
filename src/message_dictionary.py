"""Offline, bounded handling of the iOS WeChat message compression resource.
Format and published fingerprints: github.com/BlueMatthew/WechatExporter/issues/202
Only a verified compression dictionary is cached. No database keys or IPA code.
"""
import atexit
import ctypes as C
import functools
import hashlib
import os
from pathlib import Path
import stat
import tempfile
import zipfile
import zlib

FRAME = bytes.fromhex('28b52ffd')
HEADER = bytes.fromhex('37a430ec05000000')
DICT_MD5 = 'c82eb149ab0af44c0ab98d85933ef866'
RESOURCE_SHA1 = 'a85a7721a195b2166860a84208310c3b61a94b6c'
MEMBER = 'Payload/WeChat.app/MsgDict.zstd'
CACHE = Path.home() / 'Library/Application Support/WeChatExport/MsgDict-5.dict'
MAX_RESOURCE = 4 * 1024**2
MAX_MESSAGE = 16 * 1024**2
BAD = '文件与已验证的微信 5 号字典不匹配。请使用微信 iOS 安装包或对应的字典。'
_HERE = Path(__file__).resolve().parent
_BUNDLED = _HERE.name == 'Resources' and _HERE.parent.name == 'Contents'
BUILTIN = _HERE/'ThirdParty/WeChatDictionary/5.zdict' if _BUNDLED else None
BUILTIN_SHA256 = '6413a19197f497ff9d45b18c5e7c78376b7a1020bcdaec8b5a0e04d03bd21a8c'
MISSING = ('应用内的消息解压组件无法加载。请重新下载并复制整个应用。' if _BUNDLED
           else '未找到本机 libzstd，暂时无法处理 Zstd 消息。')
class Invalid(ValueError):
    pass

@functools.lru_cache(None)
def zstdlib():
    p,n,u = C.c_void_p,C.c_size_t,C.c_uint
    functions = [
        ('decompress',n,[p,n,p,n]),('isError',u,[n]),('getFrameContentSize',C.c_uint64,[p,n]),
        ('getDictID_fromFrame',u,[p,n]),('getDictID_fromDict',u,[p,n]),
        ('findFrameCompressedSize',n,[p,n]),('createDCtx',p,[]),('freeDCtx',n,[p]),
        ('createDDict',p,[p,n]),('freeDDict',n,[p]),('decompress_usingDDict',n,[p,p,n,p,n,p])
    ]
    if _BUNDLED:
        paths = (str(_HERE.parent/'Frameworks/libzstd.dylib'),)
    else:
        # Source-only CLI and developer tests, never a fallback for the app.
        paths = ('/opt/homebrew/lib/libzstd.dylib','/usr/local/lib/libzstd.dylib','/usr/lib/x86_64-linux-gnu/libzstd.so.1')
    for path in paths:
        if not os.path.isfile(path) or (_BUNDLED and os.path.islink(path)): continue
        try:
            lib=C.CDLL(path)
            for name,ret,args in functions:
                fn=getattr(lib,'ZSTD_'+name)
                fn.restype,fn.argtypes=ret,args
            return lib
        except (OSError,AttributeError):
            continue

def frame_id(blob):
    if not isinstance(blob,bytes) or not blob.startswith(FRAME): return 0
    z=zstdlib()
    return z.ZSTD_getDictID_fromFrame(blob,len(blob)) if z else 0

class Decoder:
    """Each single-threaded worker owns one prepared dictionary and context."""
    def __init__(self):
        self.ctx=self.ddict=None
        self.buffer=None
        self.capacity=0
        self.source='none'
        self.message='尚未导入微信 5 号字典。'
        atexit.register(self.close)

    @property
    def ready(self):
        return bool(self.ctx and self.ddict)

    def close(self):
        if self.ctx: zstdlib().ZSTD_freeDCtx(self.ctx)
        if self.ddict: zstdlib().ZSTD_freeDDict(self.ddict)
        self.ctx=self.ddict=None
        self.source='none'

    def prepare(self, data):
        if len(data)!=102400 or not data.startswith(HEADER) or hashlib.md5(data).hexdigest()!=DICT_MD5:
            raise Invalid(BAD)
        z=zstdlib()
        if not z: raise Invalid(MISSING)
        if z.ZSTD_getDictID_fromDict(data,len(data))!=5: raise Invalid(BAD)
        dd=z.ZSTD_createDDict(data,len(data))
        if not dd: raise Invalid(BAD)
        ctx=z.ZSTD_createDCtx()
        if not ctx:
            z.ZSTD_freeDDict(dd)
            raise Invalid('无法分配解压缓冲区。')
        self.close()
        self.ctx,self.ddict=ctx,dd
        self.message='微信 5 号字典已校验，检查和导出时将自动使用。'

    def unpack(self, blob, limit=MAX_MESSAGE):
        if not blob.startswith(FRAME): return blob
        z=zstdlib()
        if not z:return None
        did=z.ZSTD_getDictID_fromFrame(blob,len(blob))
        if did and (did!=5 or not self.ready):return None
        n=z.ZSTD_getFrameContentSize(blob,len(blob))
        if n==(1<<64)-1: n=limit
        if n>limit:return None
        # One frame per database value. Reject truncated or concatenated input.
        if z.ZSTD_findFrameCompressedSize(blob,len(blob)) != len(blob):return None
        if self.capacity<max(1,n):
            self.capacity=max(4096,n)
            self.buffer=C.create_string_buffer(self.capacity)
        if did:
            k=z.ZSTD_decompress_usingDDict(self.ctx,self.buffer,n,blob,len(blob),self.ddict)
        else:
            k=z.ZSTD_decompress(self.buffer,n,blob,len(blob))
        if z.ZSTD_isError(k) or k>n:return None
        return self.buffer[:k]

    def status(self):
        return dict(ready=self.ready,message=self.message,source=self.source)

    def load(self, cache=CACHE):
        self.close()
        if not zstdlib():
            self.message=MISSING
            return self.status()
        self.message='尚未导入微信 5 号字典。'
        # A valid explicit import takes precedence. The built-in resource
        # never populates, repairs or overwrites the user's own cache.
        try:
            if cache.is_symlink() or cache.parent.is_symlink(): raise Invalid(BAD)
            if cache.is_file():
                self.prepare(read_bounded(cache,102400))
                self.source='imported'
                return self.status()
        except (OSError,Invalid):
            self.message='本机导入的字典不可用。'
        if BUILTIN is not None and os.path.lexists(BUILTIN):
            try:
                if BUILTIN.parent.is_symlink() or BUILTIN.parent.parent.is_symlink(): raise Invalid(BAD)
                data=read_bounded(BUILTIN,102400)
                if hashlib.sha256(data).hexdigest()!=BUILTIN_SHA256: raise Invalid(BAD)
                self.prepare(data)
                self.source='bundled'
                self.message='已内置微信 5 号消息字典，查看、搜索和导出时自动使用。'
            except (OSError,Invalid):
                self.message='内置消息字典不可用。请重新获取完整应用或导入已核对的本机字典。'
        return self.status()

    def install(self, path, guard, cache=CACHE):
        z=zstdlib()
        if not z: raise Invalid(MISSING)
        data=extract_resource(path)
        if hashlib.sha1(data).hexdigest()==RESOURCE_SHA1:
            frame=unwrap(data)
            if not frame.startswith(FRAME):raise Invalid(BAD)
            size=z.ZSTD_findFrameCompressedSize(frame,len(frame))
            if z.ZSTD_isError(size) or not 0<size<=len(frame) or len(frame)-size>16:raise Invalid(BAD)
            data=self.unpack(frame[:size],102400)
        if not data:raise Invalid(BAD)
        self.prepare(data)
        folder=cache.parent
        if folder.is_symlink() or cache.is_symlink(): raise Invalid('无法安全写入字典目录。')
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        if folder.stat().st_uid!=os.getuid():raise Invalid('字典目录不属于当前用户。')
        guard(folder,len(data))
        with tempfile.NamedTemporaryFile(dir=str(folder),delete=False) as tmp:
            temp=Path(tmp.name)
            try:
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
                tmp.close()
                os.replace(temp,cache)
            finally:
                if temp.exists():temp.unlink()
        return self.load(cache)

def read_bounded(path,limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>limit: raise Invalid(BAD)
    with path.open('rb') as stream:
        data=stream.read(limit+1)
    if len(data)>limit:raise Invalid(BAD)
    return data

def extract_resource(path):
    if path.is_symlink() or not path.is_file():raise Invalid('请选择本机文件。')
    if path.suffix.casefold() not in ('.ipa','.zip'):return read_bounded(path,MAX_RESOURCE)
    # Never unpack the archive to disk or run any code from it.
    if path.stat().st_size>4*1024**3: raise Invalid('安装包过大，请直接选择 MsgDict.zstd。')
    try:
        with zipfile.ZipFile(path) as package:
            matches=[f for f in package.infolist() if f.filename==MEMBER]
            if len(matches)!=1:raise Invalid('该安装包中没有唯一的微信 MsgDict.zstd 资源。')
            f=matches[0]
            if (not 0<f.file_size<=MAX_RESOURCE or f.compress_size>MAX_RESOURCE
                or f.flag_bits&1 or stat.S_ISLNK(f.external_attr>>16)
                or f.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED)):
                raise Invalid(BAD)
            with package.open(f) as stream: data=stream.read(MAX_RESOURCE+1)
            if len(data)!=f.file_size:raise Invalid(BAD)
            return data
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError,EOFError,zlib.error) as exc:
        raise Invalid('无法读取安装包。请选择下载完整的微信 IPA。') from exc

def unwrap(data):
    # The public resource format uses CommonCrypto CBC and a fixed format constant.
    if not data or len(data)%16:raise Invalid(BAD)
    try: crypt=C.CDLL('/usr/lib/libSystem.B.dylib').CCCrypt
    except (AttributeError,OSError) as exc:raise Invalid('请在 Mac 上导入微信 IPA。') from exc
    p,n,u=C.c_void_p,C.c_size_t,C.c_uint32
    crypt.argtypes=[u,u,u,p,n,p,p,n,p,n,C.POINTER(n)]
    crypt.restype=C.c_int
    key=hashlib.md5(b'WCKey').hexdigest().encode('ascii')
    dst=C.create_string_buffer(len(data))
    used=n()
    rc=crypt(1,0,0,key,len(key),bytes(16),data,len(data),dst,len(data),C.byref(used))
    if rc or used.value!=len(data):raise Invalid(BAD)
    return dst.raw
