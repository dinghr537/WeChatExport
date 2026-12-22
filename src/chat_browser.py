"""Read-only, in-memory browsing of one explicitly selected conversation.

The app holds the pipe open while this view is visible. References and search
hits are compact arrays, not a second store of message bodies or a disk index.
"""
from array import array
from bisect import bisect_left
import base64
import contextlib
import heapq
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import sys
import unicodedata
import wave

PAGE_SIZE = 48
SNIPPET = 1800
TEXT_PAGE = 16384
MAX_REQUEST = 256 * 1024
MAX_RANGE = 512 * 1024
MEDIA_FORMATS = {'audio': {'silk','amr','ogg','mp3','m4a','wav','aac','flac','caf'},
                 'video': {'mp4','mov','3gp'}}
KINDS = {'all', 'text', 'image', 'file', 'audio', 'video', 'sticker', 'link',
         'reply', 'system', 'applet', 'payment', 'other'}
SIMPLE_TYPES = {1:'text', 3:'image', 34:'audio', 43:'video', 62:'video',
                47:'sticker', 10000:'system', 10002:'system'}


class BadRequest(ValueError):
    pass


def number(value, maximum):
    if type(value) is not int or not 0 <= value <= maximum:
        raise BadRequest()
    return value


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def page_bounds(total, selected_page, anchor):
    """Page zero is newest. In context mode, align the page containing the
    selected message around it, and keep that alignment while paging either way.
    Only the very oldest and newest pages may be shorter than PAGE_SIZE.
    """
    newest = PAGE_SIZE
    initial = 0
    if anchor is not None and total > PAGE_SIZE:
        left = max(0, min(anchor - PAGE_SIZE // 2, total - PAGE_SIZE))
        later = total - (left + PAGE_SIZE)
        newest = later % PAGE_SIZE or PAGE_SIZE
        initial = (later + PAGE_SIZE - 1) // PAGE_SIZE
    pages = 1 + (max(0,total-newest) + PAGE_SIZE-1) // PAGE_SIZE
    page = initial if selected_page is None else number(selected_page,pages-1)
    end = total if page == 0 else total - newest - (page-1)*PAGE_SIZE
    begin = max(0, end - (newest if page == 0 else PAGE_SIZE))
    return page, pages, begin, end


class Records:
    """Merge timestamp + local ID with exactly the same shard ordering as export."""
    def __init__(self, api, sources, expected):
        self.api = api
        self.sources = sources
        self.times = array('q')
        self.types = array('H')
        self.media_numbers = {}
        self.visual = {3:array('I'), 47:array('I')}
        self.shards = array('I')
        self.keys = array('q')
        self.readers = []
        self.fast = self._prepare()
        if self.fast:
            streams = (self._refs(i, *part) for i, part in enumerate(sources))
            for millis, local, part, key, kind in heapq.merge(*streams, key=lambda x: (x[0], x[1])):
                self.shards.append(part)
                self.keys.append(key)
                self._append(millis // 1000, kind, local)
        else:
            # Without a usable rowid, never guess a primary key or conflate
            # identical messages. Keep ordinal positions and walk in the same order.
            for stamp, local, _, typ, _, _ in api['ordered_messages'](sources):
                self._append(stamp, typ, local)
        if len(self.times) != expected:
            raise api['SourceChanged']()

    def _append(self, stamp, typ, local):
        index = len(self.times)
        if index % 256 == 0:
            self.api['control'].check()
        self.times.append(stamp)
        code = typ & 65535
        self.types.append(code)
        if code in self.visual:
            self.visual[code].append(index)
        if code in (3,34,43,62):
            self.media_numbers[index] = local

    def _prepare(self):
        for db, table, f, _ in self.sources:
            name = self.api['quoted'](table)
            key = f.get('rowkey')
            if not key:
                return False
            try:
                db.execute(f'SELECT {key} FROM {name} LIMIT 0')
            except sqlite3.OperationalError as exc:
                if 'no such column:' in str(exc):
                    return False
                raise
            payload = ','.join(f[k] for k in ('content', 'kind', 'who', 'sender'))
            self.readers.append((db.cursor(), f'SELECT {payload} FROM {name} WHERE {key}=?'))
        return True

    def _refs(self, part, db, table, f, book):
        stamp = self.api['time_millis'](f['stamp'])
        order = self.api['local_order'](f['local'])
        query = (f"SELECT {stamp},{f['local']},{f['rowkey']},{f['kind']} "
                 f"FROM {self.api['quoted'](table)} ORDER BY 1,{order},3")
        for millis, local, key, typ in db.execute(query):
            yield millis, self.api['num'](local), part, key, self.api['num'](typ)

    def read(self, positions):
        """Positions are in increasing order; fetch only what this operation needs."""
        if self.fast:
            for i in positions:
                reader, sql = self.readers[self.shards[i]]
                row = reader.execute(sql, (self.keys[i],)).fetchone()
                if row is None:
                    raise self.api['SourceChanged']()
                body, typ, des, sender = row
                yield i, body, self.api['num'](typ), des, sender
            return
        wanted = iter(positions)
        target = next(wanted, None)
        if target is None:
            return
        for i, (_, _, body, typ, des, sender) in enumerate(self.api['ordered_messages'](self.sources)):
            if i % 256 == 0:
                self.api['control'].check()
            if i == target:
                yield i, body, typ, des, sender
                target = next(wanted, None)
                if target is None:
                    return
        raise self.api['SourceChanged']()


class Conversation:
    def __init__(self, api, row, sources, snapshot, root, raw, manifest, source, warning, accounts):
        self.api = api
        self.row = row
        self.sources = sources
        self.book = sources[0][3]
        self.snapshot = snapshot
        self.root, self.raw, self.manifest, self.source = root, raw, manifest, source
        self.warning = warning
        self.accounts = accounts
        self.sticker_module = self.stickers = None
        self.records = Records(api, sources, row['count'])
        self.count = len(self.records.times)
        self.first = next((t for t in self.records.times if t > 0), 0)
        self.last = self.records.times[-1] if self.count else 0
        self.cached_query = self.hits = None
        self.unreadable = 0
        self.needs_dictionary = False
        self.people = self.authors = None
        self.inventory = {}
        self.duplicates = set()
        self.images = None
        self.stream = None
        self.stream_number = 0
        self.snapshot.validate()

    def kind(self, typ, text):
        code = typ & 65535
        if code != 49:
            return SIMPLE_TYPES.get(code, 'other')
        if self.api['media_type'](typ, text) == 'file':
            return 'file'
        if '<refermsg' in text.lower():
            return 'reply'
        subtype = self.api['read_part'](text, 'type')
        return {'5':'link', '57':'reply', '33':'applet', '36':'applet',
                '2000':'payment', '2001':'payment'}.get(subtype, 'other')

    def content(self, body, typ, des, sender, *, describe_sender=False):
        msg, issue, _ = self.api['decode_body'](body)
        _, who, text, _ = self.api['rendered_message'](msg, typ, des, sender, self.row, self.book, issue)
        kind = self.kind(typ, msg)
        direction = self.api['message_direction'](des, sender)
        mine = direction == 0 and kind != 'system'
        duration = None if issue else self.api['media_duration'](kind,msg)
        role = None
        if describe_sender and not mine and kind != 'system':
            if direction is None:
                role = 'unknown'
            elif self.row['kind'] in ('group','unknown') and (issue or not
                    self.api['member_prefix'](msg, self.row['kind']=='group', self.book)):
                role = 'unidentified'
        return who, text, kind, mine, issue, duration, role

    def members(self):
        if self.people is not None:
            return self.people
        people = {}
        authors = array('I')
        for i, body, typ, des, sender in self.records.read(range(self.count)):
            if i % 128 == 0:
                self.api['control'].check()
            direction = self.api['message_direction'](des, sender)
            handle = ''
            if typ & 65535 in (10000, 10002):
                key, name = 'system', '系统'
            elif direction is None:
                key, name = 'unknown', '方向未知'
            elif direction == 0:
                key, name = 'me', '我'
            elif self.row['kind'] not in ('group', 'unknown'):
                key, name = 'peer', self.row['name']
            else:
                msg, _, _ = self.api['decode_body'](body)
                matched = self.api['member_prefix'](msg, self.row['kind']=='group', self.book)
                if matched:
                    handle = matched[1]
                    key = 'member-' + self.api['checksum'](handle)
                    labels = self.book.get(key[7:], ('', []))[1]
                    name = labels[0] if labels else handle
                else:
                    key, name = 'unidentified', '无法识别的发言人'
            if key not in people:
                people[key] = dict(id=key, name=name, handle=handle if name != handle else '',
                                   count=0, ordinal=len(people))
            member = people[key]
            member['count'] += 1
            authors.append(member['ordinal'])
        self.authors, self.people = authors, list(people.values())
        return self.people

    def candidates(self, kind, senders, start, end):
        allowed = None
        if senders:
            allowed = {p['ordinal'] for p in self.members() if p['id'] in senders}
            if len(allowed) != len(senders):
                raise BadRequest()
        # Shards are merged by timestamp. Jump directly to the half-open
        # date interval, keeping every message that shares a boundary second.
        times = self.records.times
        low = 0 if start is None else bisect_left(times, start)
        high = len(times) if end is None else bisect_left(times, end, low)
        for i in range(low, high):
            if i % 256 == 0:
                self.api['control'].check()
            if allowed is not None and self.authors[i] not in allowed:
                continue
            code = self.records.types[i]
            if kind == 'all' or SIMPLE_TYPES.get(code, 'other') == kind or (
                    code == 49 and kind in ('link','file','reply','payment','applet')):
                yield i

    def matches(self, kind, words, senders, start, end):
        if not words and kind == 'all' and not senders and start is None and end is None:
            return range(self.count),0,False
        key = (kind, words, senders, start, end)
        if key == self.cached_query:
            return self.hits,self.unreadable,self.needs_dictionary
        candidates = self.candidates(kind, senders, start, end)
        hits = array('I')
        unreadable = 0
        needs_dictionary = False
        if words or kind in ('link', 'reply', 'payment', 'applet', 'file', 'other'):
            for i, body, typ, des, sender in self.records.read(candidates):
                _, text, actual, _, issue, _, _ = self.content(body, typ, des, sender)
                if issue and words:
                    needs_dictionary |= issue == self.api['NEEDS_DICTIONARY_5']
                    unreadable += 1
                    continue
                if kind != 'all' and actual != kind:
                    continue
                if words:
                    search = fold(text)
                    if not all(term in search for term in words):
                        continue
                hits.append(i)
        else:
            hits.extend(candidates)
        self.cached_query, self.hits, self.unreadable = key, hits, unreadable
        self.needs_dictionary = needs_dictionary
        return hits,unreadable,needs_dictionary

    def sequence(self, i, matches, filtering, anchor):
        # The gallery is newest-first and may have member/date filters. Inline
        # photos run in timeline order, skipping text and other media kinds.
        ids = matches if filtering else self.records.visual[self.records.types[i]]
        at = bisect_left(ids, i)
        newest_start = page_bounds(self.count,0,anchor)[2] if not filtering else 0

        def target(step):
            pos = at-step if filtering else at+step
            if not 0 <= pos < len(ids):
                return None
            if filtering:
                page = (len(ids)-1-pos)//PAGE_SIZE
            else:
                page = (max(0,newest_start-ids[pos])+PAGE_SIZE-1)//PAGE_SIZE
            return dict(id=ids[pos],page=page)

        return dict(position=len(ids)-at if filtering else at+1, total=len(ids),
                    previous=target(-1),next=target(1))

    def page(self, request):
        query = request.get('q','')
        kind = request.get('kind','all')
        senders = request.get('senders',[])
        if (not isinstance(query,str) or len(query) > 256 or not isinstance(kind,str) or kind not in KINDS
                or not isinstance(senders,list) or len(senders) > 4096
                or not all(isinstance(s,str) and len(s) <= 80 for s in senders)):
            raise BadRequest()
        start, end = request.get('start'), request.get('end')
        if start is not None:
            number(start, 32503680000)
        if end is not None:
            number(end, 32503766400)
        if start is not None and end is not None and start >= end:
            raise BadRequest()
        words = tuple(fold(query).split())
        if len(words) > 24:
            raise BadRequest()
        anchor = request.get('anchor')
        filtering = bool(words or kind != 'all' or senders or start is not None or end is not None)
        if anchor is not None:
            if filtering:
                raise BadRequest()
            number(anchor, self.count - 1)
        matches,unreadable,needs_dictionary = self.matches(kind, words, frozenset(senders), start, end)
        total = len(matches)
        page, pages, low, high = page_bounds(total,request.get('page'),anchor)
        positions = matches[low:high]
        items = []
        for i, body, typ, des, sender in self.records.read(positions):
            self.api['control'].check()
            who, text, actual, mine, issue, duration, role = self.content(body, typ, des, sender, describe_sender=True)
            if issue == self.api['NEEDS_DICTIONARY_5']:
                needs_dictionary = True
                text = '这条消息需要微信 5 号字典才能读出'
            at = max(0,fold(text).find(words[0])) if words else 0
            at = min(at, max(0,len(text)-1))
            part = at // TEXT_PAGE
            size = 320 if filtering else SNIPPET
            more = len(text) > size
            if more:
                origin = max(0, min(at - 60, len(text)-size))
                text = ('…' if origin else '') + text[origin:origin+size] + ('…' if origin+size<len(text) else '')
            if filtering and '\n' in text:
                text = ' '.join(text.split())
                more = True
            items.append(dict(id=i, stamp=self.records.times[i], who=who, me=mine,
                              text=text, kind=actual, more=more, part=part, issue=issue))
            if role:
                items[-1]['senderRole'] = role
            if duration and 0 < duration <= 86400:
                items[-1]['duration'] = duration
            if kind in ('image','sticker') or (not filtering and actual in ('image','sticker')):
                items[-1]['sequence'] = self.sequence(i,matches,filtering,anchor)
        if filtering:
            items.reverse()
        return dict(messages=items, total=total, pages=pages, page=page, first=self.first,
                    last=self.last, sourceWarning=self.warning, unreadable=unreadable,
                    needsDictionary=needs_dictionary)

    def full_text(self, request):
        i = number(request.get('id'), self.count - 1)
        _, body, typ, des, sender = next(self.records.read([i]))
        _, text, _, _, _, _, _ = self.content(body, typ, des, sender)
        pages = max(1,(len(text)+TEXT_PAGE-1)//TEXT_PAGE)
        index = number(request.get('page',0),pages-1)
        return dict(text=text[index*TEXT_PAGE:(index+1)*TEXT_PAGE], page=index, pages=pages)

    def media_file(self, ref):
        # Resolve only an inventory entry under the exact selected scope.
        # Opening each component relative to an already open directory prevents
        # following a link swapped in after inventory.
        path = ref if isinstance(ref,Path) else self.api['physical'](self.root,ref)
        if not path:
            raise FileNotFoundError()
        base = self.source if self.raw else self.root
        parts = path.relative_to(base).parts
        if not parts or any(part in ('.','..') for part in parts):
            raise ValueError()
        with contextlib.ExitStack() as stack:
            directory = self.api['naming']._dir
            fd = stack.enter_context(directory(base))
            for part in parts[:-1]:
                fd = stack.enter_context(directory(part,fd))
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            stream = os.fdopen(os.open(parts[-1], flags, dir_fd=fd),'rb')
            try:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size < 1:
                    raise ValueError()
                return stream,before
            except BaseException:
                stream.close()
                raise

    def read_photo(self, ref):
        stream,before = self.media_file(ref)
        with stream:
            if before.st_size > self.images.MAX_IMAGE:
                return None
            data = stream.read(before.st_size+1)
            self.api['check_source'](before, os.fstat(stream.fileno()))
            return data if len(data) == before.st_size else None

    def media_bucket(self, i, kind):
        name = {'image':'图片','audio':'语音','video':'视频'}[kind]
        if self.raw and self.source == self.root:
            return {},'只选择了数据库，未读取'+name+'。请改选完整备份。'
        local = self.records.media_numbers[i]
        if local <= 0:
            return {},'没有可核对的'+name+'编号'
        if kind not in self.inventory:
            sid = self.row['id']
            assets = self.api['inventory'](self.root,self.raw,[sid],{kind},self.manifest,self.source)[sid]
            self.duplicates.update(self.api['duplicates'](self.sources,{kind},assets))
            self.inventory[kind] = assets
        key = kind,local
        if key in self.duplicates:
            return {},name+'编号重复，无法确认对应文件'
        return self.inventory[kind].get(key,{}),''

    def sticker(self, i):
        # Reuse only the read side of the avatar/sticker matcher. Never trust
        # a filename or take a URL from an emoji message.
        _, body, _, _, _ = next(self.records.read([i]))
        msg, issue, _ = self.api['decode_body'](body)
        if issue:
            return dict(reason='无法读取表情包信息')
        if self.sticker_module is None:
            self.sticker_module = self.api['sibling']('local_assets')
        assets = self.sticker_module
        key = assets.sticker_key(msg)
        if not key:
            return dict(reason='表情包缺少匹配信息')
        tag = self.row['id'].split('.')[0]
        if self.stickers is None:
            self.stickers = assets.LocalAssets(self.api, self.root, self.raw, self.manifest, self.source,
                                               self.accounts, {tag}, False, True)
        data = self.stickers.sticker(tag, key)
        if not data:
            return dict(reason='备份里没有匹配的表情包')
        return dict(data=base64.b64encode(data).decode('ascii'), thumbnail=False)

    def photo(self, request):
        i = number(request.get('id'), self.count-1)
        large = request.get('large',False)
        priority = self.api['PRIORITY']['image'].split()
        offset = number(request.get('offset',0),len(priority)-1)
        if self.records.types[i] not in (3,47) or type(large) is not bool:
            raise BadRequest()
        if self.raw and self.source == self.root:
            return dict(reason='只选择了数据库，未读取图片。请改选完整备份。')
        if self.records.types[i] == 47:
            return self.sticker(i)
        bucket,reason = self.media_bucket(i,'image')
        if reason:
            return dict(reason=reason)
        return self.picture_data(bucket,priority,offset)

    def picture_data(self, bucket, priority, offset):
        if self.images is None:
            self.images = self.api['sibling']('local_images')
        previews = self.api['PREVIEWS']
        # Tiles and enlarged views use identical source priorities. Swift
        # downsamples for the display size after receiving a decodable file.
        reason = '备份中没有找到这张图片'
        for index in range(offset, len(priority)):
            ext = priority[index]
            self.api['control'].check()
            ref = bucket.get(ext)
            if not ref:
                if ext in bucket:
                    reason = '有多个同名文件，无法确认原图'
                continue
            try:
                data = self.read_photo(ref)
                if not data:
                    reason = '图片缺失、为空或过大，无法预览'
                    continue
                fmt = self.api['_preview_format'](data[:4096],'image')
                if fmt == 'wxgf':
                    try:
                        data = self.api['_preview_ffmpeg'](data,'wxgf')
                    except self.api['_preview_process'].SubprocessError:
                        data = None
                    fmt = 'jpg'
                if (not data or len(data)>self.images.MAX_IMAGE or
                        (fmt not in ('heic','avif','tif','bmp') and not self.images.detect_image(data))):
                    reason = '图片格式暂不支持或文件不完整'
                    continue
                thumb = ext in previews
                # A plausible file header does not guarantee that ImageIO can
                # decode it. Only offer another variant of this same message.
                following = next((n for n in range(index+1,len(priority)) if bucket.get(priority[n])), None)
                return dict(data=base64.b64encode(data).decode('ascii'), thumbnail=thumb, nextOffset=following)
            except (OSError,ValueError):
                reason = '图片无法读取'
        return dict(reason=reason)

    def decode_voice(self, stream, before, fmt):
        # SILK consumes the already validated open descriptor; no backup path,
        # temporary WAV or untrusted URL is passed to a decoder.
        if fmt=='silk':
            if before.st_size>8*1024**2 or not self.api['SILK'].is_file():
                raise ValueError()
            raw = self.api['_preview_run']([str(self.api['SILK']),'/dev/fd/0'], input_file=stream)
        elif fmt in ('amr','ogg'):
            if before.st_size>4*1024**2:
                raise ValueError()
            raw=self.api['_preview_ffmpeg'](stream.read(before.st_size),fmt)
        else:
            return fmt,None
        if not raw or len(raw)%2 or len(raw)>24000*2*600:
            raise ValueError()
        buffer=io.BytesIO()
        with wave.open(buffer,'wb') as audio:
            audio.setparams((1,2,24000,0,'NONE','NONE'))
            audio.writeframes(raw)
        return 'wav',buffer.getvalue()

    def playback_order(self,kind):
        return self.api['PRIORITY'][kind].split()

    def resolve_media(self, bucket, kind, probe=False, start=0):
        name = '语音' if kind=='audio' else '视频'
        priority = self.playback_order(kind)
        reason = '备份里没有这条'+name
        if kind=='video' and any(bucket.get(k) for k in self.api['PRIORITY']['poster'].split()):
            reason = '仅有封面，备份里没有视频文件'
        for index in range(start,len(priority)):
            self.api['control'].check()
            ext=priority[index]
            ref=bucket.get(ext)
            if not ref:
                if ext in bucket:
                    reason='有多个同名文件，无法确认这条'+name
                continue
            stream=None
            try:
                stream,before=self.media_file(ref)
                head=os.pread(stream.fileno(),4096,0)
                fmt=self.api['_preview_format'](head,kind)
                if fmt not in MEDIA_FORMATS[kind]:
                    reason=name+'格式暂不支持或文件不完整'
                    continue
                if probe:
                    return True,''
                data=None
                if kind=='audio':
                    fmt,data=self.decode_voice(stream,before,fmt)
                self.check_media(stream,before)
                self.stream_number+=1
                self.stream=(stream,before,data)
                stream=None
                following=next((n for n in range(index+1,len(priority)) if bucket.get(priority[n])),None)
                size=len(data) if data is not None else before.st_size
                return dict(stream=self.stream_number,length=size,format=fmt,nextOffset=following),''
            except FileNotFoundError:
                continue
            except (OSError,ValueError,wave.Error,self.api['_preview_process'].SubprocessError):
                reason=name+'文件无法读取或解码'
            finally:
                if stream is not None:
                    stream.close()
        return None,reason

    def check_media(self,stream,before):
        try:
            self.api['check_source'](before,os.fstat(stream.fileno()))
        except (OSError,self.api['Problem']):
            raise self.api['SourceChanged']('播放期间媒体文件发生变化，请重新读取备份。') from None

    def release_media(self):
        if self.stream is not None:
            self.stream[0].close()
            self.stream=None

    def playback(self,request):
        op=request['op']
        if op in ('range','release'):
            token=number(request.get('stream'),2**63-1)
            active=self.stream is not None and self.stream_number==token
            if op=='release':
                if active:
                    self.release_media()
                return dict(released=active)
            if not active:
                raise BadRequest()
            stream,before,data=self.stream
            size=len(data) if data is not None else before.st_size
            offset=number(request.get('offset'),size-1)
            length=number(request.get('length'),min(size-offset,MAX_RANGE))
            if not length:
                raise BadRequest()
            self.check_media(stream,before)
            part=os.pread(stream.fileno(),length,offset) if data is None else data[offset:offset+length]
            self.check_media(stream,before)
            if len(part)!=length:
                raise self.api['SourceChanged']('媒体读取中断，请重新读取备份。')
            return dict(data=base64.b64encode(part).decode('ascii'))

        i=number(request.get('id'),self.count-1)
        kind=SIMPLE_TYPES.get(self.records.types[i])
        if kind not in MEDIA_FORMATS or op=='poster' and kind!='video':
            raise BadRequest()
        bucket,reason=self.media_bucket(i,kind)
        if op=='poster':
            playable=False
            if not reason:
                playable,reason=self.resolve_media(bucket,kind,probe=True)
            priority=self.api['PRIORITY']['poster'].split()
            offset=number(request.get('offset',0),len(priority)-1)
            result=self.picture_data(bucket,priority,offset) if bucket else {}
            result.pop('reason',None)
            return dict(result,playable=bool(playable),thumbnail=False,reason=reason or None)
        start=number(request.get('offset',0),len(self.playback_order(kind))-1)
        self.release_media()
        if not reason:
            info,reason=self.resolve_media(bucket,kind,start=start)
            if info:
                return info
        raise self.api['Problem'](reason)

    def reply(self, request):
        if not isinstance(request,dict):
            raise BadRequest()
        op = request.get('op')
        allowed = {'page': {'kind','q','senders','start','end','page','anchor'},
                   'members': set(), 'image': {'id','large','offset'}, 'text': {'id','page'},
                   'media': {'id','offset'}, 'poster': {'id','offset'},
                   'range': {'stream','offset','length'}, 'release': {'stream'}}
        if not isinstance(op,str) or op not in allowed or set(request)-{'op'}-allowed[op]:
            raise BadRequest()
        self.snapshot.validate()
        if op=='page':
            result = self.page(request)
        elif op=='members':
            result = dict(members=self.members())
        elif op=='image':
            result = self.photo(request)
            result.setdefault('thumbnail',False)
        elif op=='text':
            result = self.full_text(request)
        else:
            result = self.playback(request)
        self.snapshot.validate()
        return result


def serve(api, *args):
    """Stream one valid JSON document. The client waits for each complete line
    before sending the next command. Closing stdin cancels the read and releases
    the source connections and any private WAL staging directory.
    """
    chat = Conversation(api,*args)
    control = api['control']
    print('{"responses":[')
    print('{"ready":true}',flush=True)
    try:
        while True:
            line = sys.stdin.buffer.readline(MAX_REQUEST+1)
            if not line:
                break
            if len(line)>MAX_REQUEST:
                print(',{"error":"筛选条件过长，请减少关键词或成员数量。"}',flush=True)
                break
            try:
                request = json.loads(line)
                result = chat.reply(request)
            except api['ExportCancelled']:
                break
            except api['SourceChanged'] as exc:
                result = dict(error=str(exc),sourceChanged=True)
            except api['Problem'] as exc:
                result = dict(error=str(exc))
            except (BadRequest, ValueError, RecursionError, OverflowError):
                result = dict(error='无法读取这些筛选条件，请清空筛选后重试。')
            except (sqlite3.Error,OSError):
                if control.requested():
                    break
                result = dict(error='无法继续读取备份，请检查磁盘连接后重新读取。',sourceChanged=True)
            print(','+json.dumps(result,ensure_ascii=False,separators=(',',':')),flush=True)
            if result.get('sourceChanged'):
                break
            del result
    finally:
        chat.release_media()
        print(']}',flush=True)
