"""Match only images that are physically present in the selected local source."""
import collections
import contextlib
import hashlib
import os
from pathlib import Path
import re

HEAD = re.compile(r'head_?img|head_?image|headpic|headicon|headportrait|headphoto|headerimg|avatar|portrait|usericon|userhead|profilepic|/head/', re.I)
STICKER = re.compile(r'emoj|emot|sticker|expression|customface|/face/|/smiley|/bqmm', re.I)
HASH = re.compile(r'(?<![a-f0-9])[a-f0-9]{32}(?![a-f0-9])', re.I)
MEMBER = re.compile(r'^([A-Za-z0-9_.@-]{2,128})(?::|\*#\*)\r?\n')
EMOJI = re.compile(r'<emoji\b[^>]{0,65536}',re.I)
CHECKSUM = re.compile(r"""\smd5\s*=\s*["']([0-9a-fA-F]{32})["']""",re.I)


def sticker_key(body):
    elm=EMOJI.search(body)
    attr=CHECKSUM.search(elm[0]) if elm else None
    return attr[1].lower() if attr else ''


class LocalAssets:
    """Account-scoped index of references. Copy files only on a message match."""
    def __init__(self,api,root,raw,manifest,source,accounts,selected,avatars,stickers):
        self.api = api
        self.layout = api['naming'].CLASSIC
        self.images = api['sibling']('local_images')
        self.avatars, self.stickers = avatars, stickers
        self.owners = {tag:base.rsplit('/',1)[-1].lower() for tag,base in accounts.items()}
        self.heads = collections.defaultdict(list)
        self.emotes = {}
        self.pending = collections.defaultdict(dict)
        self.checked = 0
        self.note_reset()
        if not (avatars or stickers):return
        api['log']('正在核对本地头像和表情文件…')
        if raw:
            # DB by itself grants no access to sibling directories.
            if root.parent != source:return
            tag = next(iter(selected))
            self.owners[tag]=source.name.lower()
            for area in source.iterdir():
                if area.is_symlink() or not area.is_dir() or not (HEAD.search(area.name) or STICKER.search(area.name)):continue
                for base, dirs, files in os.walk(area,followlinks=False):
                    for name in files:
                        api['control'].check()
                        path=Path(base)/name
                        if api['file_ok'](path):self.add(tag,str(path.relative_to(source)),path)
            return
        bases={base+'/':tag for tag,base in accounts.items()}
        with contextlib.closing(api['ro'](*manifest)) as db:
            # Let SQLite discard unrelated backup entries before decoding paths
            # in Python. These are broad hints, still checked by HEAD/STICKER.
            hints=[]
            if avatars:hints.extend(('head','avatar','portrait','usericon','profilepic'))
            if stickers:hints.extend(('emoj','emot','sticker','expression','customface','/face/','/smiley','/bqmm'))
            predicates=' OR '.join('relativePath LIKE ?' for _ in hints)
            sql='SELECT fileID,relativePath,domain FROM Files WHERE domain IN (?,?) AND ('+predicates+')'
            args=tuple(api['WXDOMAIN'])+tuple('%'+hint+'%' for hint in hints)
            for i,(fid,rel,domain) in enumerate(db.execute(sql,args),1):
                if i%512==0:
                    api['control'].check()
                    if api['control'].progress_due():
                        api['log'](f'正在核对本地头像和表情 · 已检查 {i:,} 条记录')
                if not (isinstance(fid,str) and isinstance(rel,str) and isinstance(domain,str)):continue
                if not ((avatars and HEAD.search(rel)) or (stickers and STICKER.search(rel))):continue
                if rel.startswith('/') or '..' in rel.split('/'):continue
                full=domain+'/'+rel
                owners=[tag for base,tag in bases.items() if full.startswith(base)]
                if len(owners)>1:continue
                tag=owners[0] if owners else None
                if not tag:
                    # HeadImg can live outside Documents/<account>. A backup
                    # containing one known chat database may still contain
                    # another account's images. Require one exact owner hash.
                    dirs={v for v in rel.lower().split('/')[:-1] if HASH.fullmatch(v)}
                    matches=[t for t,key in self.owners.items() if dirs=={key}]
                    if len(matches)==1:tag=matches[0]
                if tag not in selected:continue
                path=api['physical'](root,fid)
                if path:self.add(tag,rel,path)

    def add(self,tag,rel,path):
        self.api['control'].check()
        if self.avatars and HEAD.search(rel) and not re.search('appicon',rel,re.I):
            keys=HASH.findall(rel.rsplit('/',1)[-1].lower())
            if len(keys)==1:self.heads[tag,keys[0]].append(path)
        elif self.stickers and STICKER.search(rel):
            # Index names only. A chat without any stickers should never cause
            # all of the account's sticker packages to be read and decompressed.
            keys=HASH.findall(rel.rsplit('/',1)[-1].lower())
            hint=keys[0] if len(keys)==1 else None
            self.pending[tag].setdefault(hint,[]).append(path)

    def sticker(self,tag,key):
        if not key:return None
        known=self.emotes.get((tag,key))
        if known:
            for data in self.images.iter_payloads(known):
                self.api['control'].check()
                if hashlib.md5(data).hexdigest()==key:return data
            self.emotes.pop((tag,key),None)
        pending=self.pending[tag]
        while pending:
            self.api['control'].check()
            # A name can prioritize a candidate but never confirm a match.
            if key in pending:hint,paths=key,pending.pop(key)
            else:hint,paths=pending.popitem()
            path=paths.pop()
            if paths:pending[hint]=paths
            self.checked+=1
            if self.checked%32==0 and self.api['control'].progress_due():
                self.api['log'](f'正在匹配本地表情 · 已检查 {self.checked:,} 个文件')
            match=None
            for data in self.images.iter_payloads(path):
                self.api['control'].check()
                digest=hashlib.md5(data).hexdigest()
                self.emotes.setdefault((tag,digest),path)
                if digest==key:match=data
            if match is not None:return match
        return None

    def begin_folder(self):
        # Cache source matches across chats, never paths from another output.
        self.cache={}
        self.folder_stickers=0

    def note_reset(self):
        self.begin_folder()
        self.contacts=self.sessions=self.matched=self.total=0
        self.portraits=set()
        self.members=set()

    def store(self,out,category,data,stamp=None):
        ext=self.images.detect_image(data)
        if not ext:return ''
        folder=self.api['output_subfolder'](out,*self.layout.area(None,'sticker' if category=='stickers' else 'avatar'))
        if self.layout.single and category=='stickers':
            key=self.api['naming'].media_stem(stamp,self.folder_stickers,'sticker')
        else:
            key=hashlib.sha256(data).hexdigest()[:32]
        target=folder/(key+'.'+ext)
        if target.is_symlink():
            raise ValueError('图片文件冲突。')
        if target.exists():
            if not target.is_file() or target.stat().st_size!=len(data) or target.read_bytes()!=data:raise ValueError('图片文件冲突。')
        else:
            self.api['guard'](out,len(data))
            with target.open('xb') as stream:stream.write(data)
        return target.relative_to(out).as_posix()

    def portrait(self,out,tag,key):
        cache_key=('head',tag,key)
        if cache_key not in self.cache:
            self.cache[cache_key]=''
            best=None
            for p in self.heads.get((tag,key),()):
                self.api['control'].check()
                try:
                    if not self.api['file_ok'](p) or p.stat().st_size>10*1024**2:continue
                    with open(p,'rb',opener=lambda name,flags: os.open(name,flags|os.O_NOFOLLOW|os.O_NONBLOCK)) as f:
                        data=f.read(10*1024**2+1)
                except OSError:continue
                if self.images.detect_image(data) and (best is None or len(data)>len(best)):best=data
            if best:
                link=self.store(out,'avatars',best)
                self.portraits.add(link)
                self.cache[cache_key]=link
        return self.cache[cache_key]

    def chat(self,out,row):
        if not self.avatars:return
        tag,digest=row['id'].split('.')
        self.sessions+=1
        link=self.portrait(out,tag,digest)
        if link:
            row['avatar']=link
            self.contacts+=1
        own=self.portrait(out,tag,self.owners.get(tag,''))
        if own:row['selfAvatar']=own

    def message(self,out,row,m,body,typ):
        tag=row['id'].split('.')[0]
        if self.avatars and row['kind']=='group' and not m['me'] and m['k']!='system' and m['who']!='方向未知':
            sender=MEMBER.match(body)
            if sender:
                link=self.portrait(out,tag,self.api['checksum'](sender[1]))
                if link:
                    m['avatar']=link
                    self.members.add(link)
        if not self.stickers or typ&65535!=47:return
        self.total+=1
        self.folder_stickers+=1
        m['k']='sticker'
        key=sticker_key(body)
        cache_key=('sticker',tag,key)
        if cache_key not in self.cache:
            data=self.sticker(tag,key)
            self.cache[cache_key]=self.store(out,'stickers',data,m.get('t')) if data else ''
        if self.cache[cache_key]:
            m['src']=self.cache[cache_key]
            m.pop('missing',None)
            self.matched+=1
        elif not m.get('src'):m['missing']='备份中未找到表情原图'

    def note(self):
        parts=[]
        if self.avatars and self.portraits:parts.append(f'已保存 {len(self.portraits):,} 张头像。')
        if self.stickers and self.matched:parts.append(f'已保存 {self.matched:,} 条表情包的原图。')
        return ''.join(parts)
