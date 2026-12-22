"""Offline, one-conversation browsing. All data and images are invented."""
import base64
from contextlib import closing, contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import wave
from unittest.mock import patch


CLI = Path(__file__).resolve().with_name('wechat_txt.py')
DEMO = CLI.parent.parent / 'MediaDemo'


def files(root):
    return {p.relative_to(root): hashlib.sha256(p.read_bytes()).digest()
            for p in root.rglob('*') if p.is_file()}


class BrowserTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.root), TMPDIR=str(self.root))
        env.start()
        self.addCleanup(env.stop)
        self.source = self.root / "Source"
        self.source.mkdir()
        self.db = self.source / "DB"
        self.db.mkdir()
        self.user = "sample@chatroom"
        self.digest = hashlib.md5(self.user.encode()).hexdigest()
        self.table = "Chat_" + self.digest
        for i in range(2):
            with closing(sqlite3.connect(self.db / f"message_{i}.sqlite")) as c, c:
                c.execute("CREATE TABLE Friend(userName TEXT, remark TEXT)")
                c.executemany("INSERT INTO Friend VALUES (?,?)",
                              [(self.user, "Fixture"), ("member_a", "Twin"), ("member_b", "Twin")])
                c.execute(f"CREATE TABLE {self.table}(Message TEXT, CreateTime, MesLocalID, Des, Type)")
                rows = [(("member_a" if n%2==0 else "member_b") + f":\nEntry {n} fox",
                         str(1700000000000 + 1500*n), n+1, 1, 1) for n in range(i,127,2)]
                c.executemany(f"INSERT INTO {self.table} VALUES(?,?,?,?,?)", rows)
        with closing(sqlite3.connect(self.db / 'message_0.sqlite')) as c, c:
            c.execute("CREATE TABLE Chat_"+"d"*32+"(Message,CreateTime)")
            c.execute("INSERT INTO Chat_"+"d"*32+" VALUES('different conversation',1700001000)")

    def command(self, action, *args):
        return [sys.executable,'-I','-B',str(CLI),action,'--source',str(self.source),*args]

    def index(self):
        r=subprocess.run(self.command('index'),capture_output=True,text=True,cwd=self.root,timeout=20)
        self.assertEqual(r.returncode,0)
        data=json.loads(r.stdout)
        self.version=data['sourceToken']
        return data['sessions']

    def check_progress(self, progress):
        for marker in (self.user,'Twin','member_a','fox','different conversation',str(self.root),'fixture-secret'):
            self.assertNotIn(marker,progress)

    def browse(self,sid,*requests):
        payload=''.join(json.dumps(msg,ensure_ascii=False)+'\n' for msg in ([sid],*requests))
        p=subprocess.run(self.command('browse','--source-token',self.version),
                         input=payload,capture_output=True,text=True,cwd=self.root,timeout=30)
        self.check_progress(p.stderr)
        self.assertEqual(p.returncode,0)
        data=json.loads(p.stdout)
        self.assertNotIn('different conversation',p.stdout)
        self.assertNotIn(str(self.root),p.stdout)
        self.assertTrue(data['responses'][0]['ready'])
        self.assertEqual(len(data['responses']),1+len(requests))
        return data['responses'][1:]

    @contextmanager
    def live(self,sid):
        with subprocess.Popen(self.command('browse','--source-token',self.version,'--cancel-on-eof'),
                              stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              cwd=self.root,text=True) as p:
            def send(msg):
                p.stdin.write(json.dumps(msg)+'\n')
                p.stdin.flush()
                return json.loads(p.stdout.readline().lstrip(','))
            try:
                p.stdin.write(json.dumps([sid])+'\n')
                p.stdin.flush()
                self.assertEqual(p.stdout.readline().strip(),'{"responses":[')
                self.assertTrue(json.loads(p.stdout.readline())['ready'])
                yield send
                p.stdin.close()
                self.assertEqual(p.wait(timeout=5),0)
                self.assertEqual(p.stdout.read().strip(),']}')
                self.check_progress(p.stderr.read())
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()

    def make_audio(self, payload, local=7):
        audio=self.source/'Audio'/self.digest
        audio.mkdir(parents=True,exist_ok=True)
        media=audio/f'{local}.aud'
        media.write_bytes(payload)
        with closing(sqlite3.connect(self.db/f'message_{(local-1)%2}.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Type=34,Message=? WHERE MesLocalID=?",
                       ('member_a:\n<msg><voicemsg voicelength="2300"/></msg>',local))
        return media

    def sample_wave(self):
        stream=io.BytesIO()
        with wave.open(stream,'wb') as audio:
            audio.setparams((1,2,24000,0,'NONE','NONE'))
            audio.writeframes(b'\x02\x00'*320000)
        return stream.getvalue()

    def test_export_keeps_media_suffixes_available_in_browser(self):
        # Synthetic signatures test selection of the actual file, not codec support.
        audio={7:('caf',b'caff'+bytes(24)),9:('flac',b'fLaC'+bytes(24))}
        movie=b'\0\0\0\x18ftyp3gp5\0\0\0\0isom3gp5'
        video={11:('3gp',movie+b'1'),13:('3gpp',movie+b'2')}
        for local,(ext,data) in audio.items():
            file=self.make_audio(data,local)
            file.rename(file.with_suffix('.'+ext))
        area=self.source/'Video'/self.digest
        area.mkdir(parents=True)
        with closing(sqlite3.connect(self.db/'message_0.sqlite')) as db,db:
            for local,(ext,data) in video.items():
                (area/f'{local}.{ext}').write_bytes(data)
                db.execute(f"UPDATE {self.table} SET Type=43 WHERE MesLocalID=?", (local,))
        sid=next(row['id'] for row in self.index() if row['count']==127)
        before=files(self.source)
        live=self.browse(sid,*(dict(op='media',id=i-1) for i in (*audio,*video)))
        self.assertEqual([x['format'] for x in live],['caf','flac','3gp','3gp'])
        dest=self.root/'export'
        dest.mkdir()
        p=subprocess.run(self.command('export','--id',sid,'--output',dest,
                         '--formats','html,txt','--include','audio,video'),capture_output=True,timeout=20)
        self.assertEqual(p.returncode,0)
        doc=json.loads(p.stdout)
        self.assertEqual((doc['messages'],doc['media'],doc['missing']),(4,4,0))
        folder=Path(doc['output'])
        saved=[f.read_bytes() for f in (folder/'聊天文件').rglob('*') if f.is_file()]
        self.assertCountEqual(saved,[data for ext,data in (*audio.values(),*video.values())])
        verify=subprocess.run(self.command('verify','--folder',folder),capture_output=True,timeout=20)
        self.assertEqual(verify.returncode,0)
        self.assertEqual(files(self.source),before)

    def test_date_window_keeps_all_ties_across_shards(self):
        for i in range(2):
            with closing(sqlite3.connect(self.db/f'message_{i}.sqlite')) as db,db:
                db.execute(f"UPDATE {self.table} SET CreateTime=1700000029999 WHERE MesLocalID<3")
                db.execute(f"UPDATE {self.table} SET CreateTime=1700000030000 WHERE MesLocalID BETWEEN 3 AND 6")
                db.execute(f"UPDATE {self.table} SET CreateTime=1700000031000 WHERE MesLocalID>=7")
        sid=next(row['id'] for row in self.index() if row['count']==127)
        one,prior,after,empty=self.browse(sid,
            dict(op='page',start=1700000030,end=1700000031,q='fox'),
            dict(op='page',end=1700000030), dict(op='page',start=1700000031),
            dict(op='page',start=1700000032))
        self.assertEqual([m['id'] for m in one['messages']],[5,4,3,2])
        self.assertEqual([x['total'] for x in (one,prior,after,empty)],[4,2,121,0])

    def test_media_range_and_lifetime(self):
        data=self.sample_wave()
        self.make_audio(data)
        sid=next(s['id'] for s in self.index() if s['count']==127)
        before=files(self.root)
        with self.live(sid) as send:
            item=send(dict(op='page',kind='audio'))['messages'][0]
            self.assertEqual((item['id'],item.get('duration')),(6,2.3))
            self.assertNotIn('data',item)
            self.assertIn('error',send(dict(op='media',id=0)))
            self.assertIn('error',send(dict(op='media',id=6,path='../fixture-secret')))
            opened=send(dict(op='media',id=6))
            self.assertEqual((opened['format'],opened['length']),('wav',len(data)))
            self.assertNotIn('path',opened)
            self.assertNotIn('data',opened)
            req=dict(op='range',stream=opened['stream'],offset=0,length=111)
            self.assertTrue(base64.b64decode(send(req)['data'])==data[:111])
            self.assertTrue(base64.b64decode(send(dict(req,offset=600000))['data'])==data[600000:600111])
            for bad in (dict(offset=-1),dict(offset=len(data)),dict(length=0),dict(length=524289),
                        dict(length=True),dict(stream=-1),dict(path='fixture-secret'),dict(offset=len(data)-1)):
                self.assertIn('error',send(dict(req,**bad)))
            second=send(dict(op='media',id=6))
            self.assertNotEqual(opened['stream'],second['stream'])
            self.assertIn('error',send(req))
            self.assertFalse(send(dict(op='release',stream=opened['stream']))['released'])
            req['stream']=second['stream']
            self.assertTrue(base64.b64decode(send(req)['data'])==data[:111])
            self.assertTrue(send(dict(op='release',stream=second['stream']))['released'])
            self.assertIn('error',send(req))
        self.assertEqual(before,files(self.root))
        self.source=self.db
        self.index()
        refused,=self.browse(sid,dict(op='media',id=6))
        self.assertIn('数据库',refused['error'])

    def test_reject_media_aliases_duplicates_and_mutations(self):
        data=self.sample_wave()
        media=self.make_audio(data)
        other=media.with_name('unrelated')
        other.write_bytes(data)
        sid=next(s['id'] for s in self.index() if s['count']==127)
        with self.live(sid) as send:
            first=send(dict(op='media',id=6))
            media.write_bytes(data[:300])
            error=send(dict(op='range',stream=first['stream'],offset=0,length=10))
            self.assertTrue(error.get('sourceChanged'))
        media.unlink()
        media.symlink_to(other)
        refused,=self.browse(sid,dict(op='media',id=6))
        self.assertIn('error',refused)
        media.unlink()
        media.write_bytes(b'#EXTM3U\nhttps://example.invalid/fixture-secret\n')
        refused,=self.browse(sid,dict(op='media',id=6))
        self.assertIn('error',refused)
        self.assertNotIn('fixture-secret',str(refused))
        media.write_bytes(data)
        with closing(sqlite3.connect(self.db/'message_1.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Type=34,MesLocalID=7 WHERE MesLocalID=2")
        self.index()
        dup,=self.browse(sid,dict(op='media',id=6))
        self.assertIn('重复',dup['error'])

    def test_large_video_tail_and_unsupported_variant_fallback(self):
        video=self.source/'Video'/self.digest
        video.mkdir(parents=True)
        with closing(sqlite3.connect(self.db/'message_0.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Type=62 WHERE MesLocalID=7")
        (video/'7.mp4').write_bytes(b'action cannot be guessed by suffix')
        movie=video/'7.video'
        end=130*1024**2
        with movie.open('wb') as output:
            output.write(b'\0\0\0\x18ftypisom\0\0\0\0isommp42')
            output.seek(end-8)
            output.write(b'end-test')
        sid=next(s['id'] for s in self.index() if s['count']==127)
        with self.live(sid) as send:
            info=send(dict(op='media',id=6))
            self.assertEqual((info['format'],info['length']),('mp4',end))
            self.assertNotIn('data',info)
            tail=send(dict(op='range',stream=info['stream'],offset=end-8,length=8))
            self.assertEqual(base64.b64decode(tail['data']),b'end-test')
            self.assertTrue(send(dict(op='poster',id=6))['playable'])
            self.assertIn('data',send(dict(op='range',stream=info['stream'],offset=0,length=8)))

    @unittest.skipUnless((CLI.parent/'WeChatSilk').is_file() and (CLI.parent.parent/'silk/tone-1.silk').is_file(),
                         'requires the build script’s decoder and synthetic SILK tones')
    def test_silk_voices_and_bad_silk(self):
        for count in (1,2,5):
            media=self.make_audio((CLI.parent.parent/f'silk/tone-{count}.silk').read_bytes())
            sid=next(s['id'] for s in self.index() if s['count']==127)
            before=files(self.root)
            with self.live(sid) as send:
                audio=send(dict(op='media',id=6))
                self.assertEqual(audio['format'],'wav')
                reply=send(dict(op='range',stream=audio['stream'],offset=0,length=audio['length']))
                with wave.open(io.BytesIO(base64.b64decode(reply['data'])),'rb') as track:
                    self.assertEqual((track.getnchannels(),track.getframerate(),track.getnframes()),(1,24000,24000))
                    self.assertTrue(any(track.readframes(24000)))
            self.assertEqual(before,files(self.root))
        media.write_bytes(b'#!SILK_V3\x01')
        bad,=self.browse(sid,dict(op='media',id=6))
        self.assertIn('error',bad)
        self.assertNotIn('stream',bad)

    @unittest.skipUnless((DEMO/'Info.plist').is_file(), 'requires the build script’s generated fixture')
    def test_finder_streaming_and_poster_only(self):
        self.assertEqual(plistlib.loads((DEMO/'Info.plist').read_bytes()).get('Unique Identifier'),
                         'SyntheticMediaDemo-v2')
        shutil.copytree(DEMO,self.source/'Finder')
        self.source=self.source/'Finder'
        chats=self.index()
        before=files(self.root)
        group=next(s['id'] for s in chats if s['count']==612)
        with self.live(group) as send:
            for kind,idx,fmt,name in (('audio',607,'mp3','608.aud'),('video',605,'mp4','606.mp4')):
                page=send(dict(op='page',kind=kind))
                item=page['messages'][0]
                self.assertEqual((item['id'],item.get('duration')),(idx,3))
                if kind=='video':
                    poster=send(dict(op='poster',id=idx))
                    self.assertTrue(poster['playable'])
                    self.assertGreater(len(base64.b64decode(poster['data'])),100)
                opened=send(dict(op='media',id=idx))
                self.assertEqual(opened['format'],fmt)
                data=bytearray()
                for offset in range(0,opened['length'],12001):
                    size=min(12001,opened['length']-offset)
                    part=send(dict(op='range',stream=opened['stream'],offset=offset,length=size))
                    data.extend(base64.b64decode(part['data']))
                with closing(sqlite3.connect((self.source/'Manifest.db').as_uri()+'?mode=ro',uri=True)) as db:
                    fid=db.execute('SELECT fileID FROM Files WHERE relativePath LIKE ?',('%/'+name,)).fetchone()[0]
                self.assertTrue(data==(self.source/fid[:2]/fid).read_bytes())
        peer=next(s['id'] for s in chats if s['user']=='wxid_demo_zhou')
        cover,error=self.browse(peer,dict(op='poster',id=4),dict(op='media',id=4))
        self.assertFalse(cover['playable'])
        self.assertIn('data',cover)
        self.assertIn('封面',error['error'])
        self.assertEqual(before,files(self.root))

    def test_history_filter_members_and_context(self):
        sid=next(s['id'] for s in self.index() if s['count']==127)
        before=files(self.root)
        with self.live(sid) as send:
            latest=send(dict(op='page'))
            self.assertEqual(latest['total'],127)
            descending=send(dict(op='page',kind='text',page=2))
            self.assertEqual(descending['messages'][0]['id'],30)
            self.assertEqual(latest['messages'][-1]['text'],'Entry 126 fox')
            ids=[m['id'] for m in latest['messages']]
            for page in range(1,latest['pages']):
                other=send(dict(op='page',page=page))
                ids=[m['id'] for m in other['messages']]+ids
            self.assertEqual(ids,list(range(127)))
            members=send(dict(op='members'))['members']
            self.assertEqual(len(members),2)
            self.assertEqual(len({m['id'] for m in members}),2)
            self.assertEqual({m['name'] for m in members},{'Twin'})
            author=next(m['id'] for m in members if m['count']==64)
            query=dict(op='page',q='ＦＯＸ  Entry',kind='text',senders=[author],
                       start=1700000030,end=1700000045)
            results=send(query)
            self.assertEqual([m['id'] for m in results['messages']],[28,26,24,22,20])
            self.assertEqual(send(dict(query,kind='image'))['total'],0)
            around=send(dict(op='page',anchor=24))
            self.assertIn(23,[m['id'] for m in around['messages']])
            self.assertEqual(around['total'],127)
            self.assertEqual(send(query),results)
            self.assertEqual(send(dict(query,q='different conversation'))['total'],0)
        self.assertEqual(before,files(self.root))

    def test_context_at_page_boundaries_includes_both_neighbors(self):
        sid=next(s['id'] for s in self.index() if s['count']==127)
        with self.live(sid) as send:
            for matched in (30,31,78,79,90):
                target=send(dict(op='page',anchor=matched))
                positions=[r['id'] for r in target['messages']]
                self.assertTrue({matched-1,matched,matched+1} <= set(positions))
                all_rows=[]
                for number in reversed(range(target['pages'])):
                    p=send(dict(op='page',anchor=matched,page=number))
                    all_rows.extend(m['id'] for m in p['messages'])
                self.assertEqual(all_rows,list(range(127)))

    def test_picture_navigation_across_messages_and_filtered_pages(self):
        # Two groups of images separated by a full page of messages and a
        # sticker. The timeline and filtered grid run in opposite directions.
        for i in range(2):
            with closing(sqlite3.connect(self.db/f'message_{i}.sqlite')) as db,db:
                db.execute(f"UPDATE {self.table} SET Type=3 WHERE MesLocalID<=55 OR MesLocalID>=120")
                db.execute(f"UPDATE {self.table} SET Type=47 WHERE MesLocalID=81")
        sid=next(s['id'] for s in self.index() if s['count']==127)
        with self.live(sid) as send:
            for args in [{},{'anchor':54},{'anchor':118},{'kind':'image'},
                         {'kind':'image','start':1700000060},{'kind':'sticker'}]:
                pages=send(dict(op='page',**args))['pages']
                rows=[]
                for page in (range(pages) if 'kind' in args else reversed(range(pages))):
                    result=send(dict(op='page',page=page,**args))
                    rows.extend((page,m) for m in result['messages'] if m['kind']==args.get('kind','image'))
                self.assertTrue(rows)
                for pos,(_,msg) in enumerate(rows):
                    seq=msg['sequence']
                    self.assertEqual((seq['position'],seq['total']),(pos+1,len(rows)))
                    for label,n in [('previous',pos-1),('next',pos+1)]:
                        expected=None if n<0 or n>=len(rows) else {'id':rows[n][1]['id'],'page':rows[n][0]}
                        self.assertEqual(seq[label],expected)

    def test_long_content_and_safe_system_fields(self):
        with closing(sqlite3.connect(self.db/'message_0.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Message=? WHERE MesLocalID=127",
                       ('member_a:\n'+'a'*24000+' needle at end',))
            db.execute(f"UPDATE {self.table} SET Type=10000,Message='<sysmsg><key>fixture-secret</key></sysmsg>' WHERE MesLocalID=125")
        sid=next(s['id'] for s in self.index() if s['count']==127)
        hit,system,part,rest=self.browse(sid,dict(op='page',q='needle'),
                         dict(op='page',kind='system'),dict(op='text',id=126),dict(op='text',id=126,page=1))
        self.assertEqual(hit['total'],1)
        self.assertIn('needle',hit['messages'][0]['text'])
        self.assertTrue(hit['messages'][0]['more'])
        self.assertEqual(hit['messages'][0]['part'],1)
        self.assertNotIn('fixture-secret',str(system))
        self.assertEqual(part['text']+rest['text'],'a'*24000+' needle at end')

    def test_identity_required_and_untrusted_request_rejected(self):
        rows=self.index()
        for ids in ([],[s['id'] for s in rows]):
            p=subprocess.run(self.command('browse','--source-token',self.version),input=json.dumps(ids)+'\n',
                             text=True,capture_output=True,timeout=10,cwd=self.root)
            self.assertNotEqual(p.returncode,0)
            self.assertIn('error',json.loads(p.stdout))
        sid=next(s['id'] for s in rows if s['count']==127)
        replies=self.browse(sid,dict(op='page',page=-1),dict(op='image',id=-1),
                            dict(op='image',id=0,path='../fixture-secret'),dict(op='image',id=2),
                            dict(op='image',id=6,offset=-1),dict(op='image',id=6,offset=10000),
                            dict(op='page',kind='invalid'),dict(op='page',start=4,end=3))
        for r in replies:
            self.assertIn('error',r)
            self.assertNotIn('fixture-secret',str(r))

    def test_source_change_invalidates_session(self):
        sid=next(s['id'] for s in self.index() if s['count']==127)
        with self.live(sid) as send:
            self.assertEqual(send(dict(op='page'))['total'],127)
            os.utime(self.db/'message_1.sqlite',None)
            error=send(dict(op='page',q='fox'))
            self.assertTrue(error['sourceChanged'])
            self.assertNotIn('messages',error)

    def test_wal_is_staged_once_and_released_on_close(self):
        with closing(sqlite3.connect(self.db/'message_1.sqlite')) as db:
            self.assertEqual(db.execute("PRAGMA journal_mode=WAL").fetchone()[0],"wal")
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute(f"INSERT INTO {self.table} VALUES('recent marker',1700005000,501,0,1)")
            db.commit()
            before = files(self.root)
            sid = next(s['id'] for s in self.index() if s['count']==128)
            with self.live(sid) as send:
                one = send(dict(op='page'))
                self.assertEqual(one['messages'][-1]['text'],'recent marker')
                staged = list(self.root.glob('wechat-txt-*'))
                self.assertEqual(len(staged),1)
                self.assertFalse(staged[0].stat().st_mode & 0o077)
                self.assertEqual(send(dict(op='page',q='recent marker'))['total'],1)
                self.assertEqual(staged,list(self.root.glob('wechat-txt-*')))
            self.assertFalse(list(self.root.glob('wechat-txt-*')))
            self.assertEqual(before,files(self.root))

    def test_no_rowid_and_same_second_match_export_order(self):
        with closing(sqlite3.connect(self.db/'message_2.sqlite')) as db,db:
            db.execute(f"CREATE TABLE {self.table}(Message,CreateTime,k INTEGER PRIMARY KEY,Type,Des) WITHOUT ROWID")
            db.executemany(f"INSERT INTO {self.table} VALUES(?,1700003000,?,1,0)",
                           [(str(i),i) for i in range(110)])
        sid=next(s['id'] for s in self.index() if s['count']==237)
        latest,other=self.browse(sid,dict(op='page'),dict(op='page',q='109',senders=['me']))
        self.assertEqual([m['text'] for m in latest['messages']],[str(i) for i in range(62,110)])
        self.assertEqual(other['messages'][0]['id'],236)

    def test_bad_bodies_report_incomplete_search_without_matching_error_text(self):
        with closing(sqlite3.connect(self.db/'message_1.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Message=? WHERE MesLocalID=2",(b'\xff\x80\x80',))
        sid=next(s['id'] for s in self.index() if s['count']==127)
        query,again,valid=self.browse(sid,dict(op='page',q='二进制'),dict(op='page',q='二进制'),
                                      dict(op='page',start=1700000005,q='fox'))
        self.assertEqual(query['total'],0)
        self.assertEqual(query['unreadable'],1)
        self.assertFalse(query['needsDictionary'])
        self.assertEqual(query,again)
        self.assertEqual(valid['unreadable'],0)

    def test_dictionary_help_only_for_affected_messages_or_search(self):
        # A synthetic one-byte Zstandard frame declaring dictionary ID 5.
        # The fixture contains no dictionary or proprietary payload.
        literal='需要 Zstd 字典（编号 5）'
        frame=bytes.fromhex('28 b5 2f fd 21 05 01 09 00 00 61')
        with closing(sqlite3.connect(self.db/'message_1.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Message=? WHERE MesLocalID=2",(frame,))
            db.execute(f"UPDATE {self.table} SET Message=? WHERE MesLocalID=126",(literal,))
        sid=next(s['id'] for s in self.index() if s['count']==127)
        latest,early,search,cached,other=self.browse(sid,dict(op='page'),dict(op='page',page=2),
            dict(op='page',q='fox'),dict(op='page',q='fox'),dict(op='page',q='fox',start=1700000010))
        self.assertFalse(latest['needsDictionary'])
        self.assertTrue(any(m['text']==literal and not m['issue'] for m in latest['messages']))
        self.assertTrue(early['needsDictionary'])
        self.assertTrue(search['needsDictionary'])
        self.assertEqual(search,cached)
        self.assertFalse(other['needsDictionary'])

    def test_specific_categories_and_date_boundary(self):
        with closing(sqlite3.connect(self.db/'message_1.sqlite')) as db,db:
            for i,subtype in enumerate((5,6,33,2000,57,2001)):
                msg=f"<msg><appmsg><title>item {i}</title><type>{subtype}</type></appmsg></msg>"
                db.execute(f"INSERT INTO {self.table} VALUES(?,?,?,?,?)",(msg,1700100000+i,200+i,1,49))
        sid=next(s['id'] for s in self.index() if s['count']==133)
        kinds={'link':1,'file':1,'applet':1,'payment':2,'reply':1,'other':0}
        reports=self.browse(sid,*(dict(op='page',kind=kind,start=1700100000)for kind in kinds),
                            dict(op='page',kind='payment',start=1700100003,end=1700100005))
        self.assertEqual([r['total'] for r in reports],list(kinds.values())+[1])

    def test_image_match_and_no_parent_scan_for_database_only(self):
        picture = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        album = self.source / 'Img' / self.digest
        album.mkdir(parents=True)
        (album/'7.pic').write_bytes(picture)
        with closing(sqlite3.connect(self.db/'message_0.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Type=3 WHERE MesLocalID=7")
        sid=next(s['id'] for s in self.index() if s['count']==127)
        before=files(self.root)
        page,photo=self.browse(sid,dict(op='page',kind='image'),dict(op='image',id=6,large=True))
        self.assertEqual(page['total'],1)
        self.assertEqual(base64.b64decode(photo['data']),picture)
        self.assertFalse(photo['thumbnail'])
        self.source=self.db
        self.index()
        limited,=self.browse(sid,dict(op='image',id=6))
        self.assertNotIn('data',limited)
        self.assertIn('数据库',limited['reason'])
        self.assertEqual(before,files(self.root))

    def test_duplicate_local_images_and_links_are_not_opened(self):
        for i in range(2):
            with closing(sqlite3.connect(self.db/f'message_{i}.sqlite')) as db,db:
                db.execute(f"UPDATE {self.table} SET Type=3,MesLocalID=1 WHERE MesLocalID=?",(i+1,))
        with closing(sqlite3.connect(self.db/'message_0.sqlite')) as db,db:
            db.execute(f"UPDATE {self.table} SET Type=3 WHERE MesLocalID=3")
        album=self.source/'Img'/self.digest
        album.mkdir(parents=True)
        (album/'1.pic').write_bytes(b'fixture-secret')
        (album/'3.pic').symlink_to(album/'1.pic')
        sid=next(s['id'] for s in self.index() if s['count']==127)
        one,two,three=self.browse(sid,*(dict(op='image',id=i) for i in range(3)))
        self.assertTrue(all('data' not in entry for entry in (one,two,three)))
        self.assertIn('重复',one['reason'])
        self.assertEqual(one,two)

    @unittest.skipUnless((DEMO/'Info.plist').is_file(), 'requires the build script’s generated fixture')
    def test_finder_images_and_cross_account_isolation(self):
        self.assertEqual(plistlib.loads((DEMO/'Info.plist').read_bytes()).get('Unique Identifier'),
                         'SyntheticMediaDemo-v2')
        shutil.copytree(DEMO,self.source/'Finder')
        self.source=self.source/'Finder'
        rows=self.index()
        before=files(self.root)
        group=next(c['id'] for c in rows if c['count']==612)
        first=next(c for c in rows if c['count']==6)
        second=next(c for c in rows if c['user']==first['user'] and c['account']!=first['account'])
        filepage,replies,photos,full=self.browse(group,dict(op='page',kind='file',q='路线 txt'),
                         dict(op='page',kind='reply'),dict(op='page',kind='image'),dict(op='image',id=602,large=True))
        self.assertEqual((filepage['total'],replies['total'],photos['total']),(1,2,1))
        self.assertFalse(full['thumbnail'])
        self.assertGreater(len(base64.b64decode(full['data'])),100)
        with self.live(group) as send:
            mid=send(dict(op='image',id=602,large=True,offset=full['nextOffset']))
            self.assertFalse(mid['thumbnail'])
            self.assertNotEqual(mid['data'],full['data'])
            tiny=send(dict(op='image',id=602,large=True,offset=mid['nextOffset']))
            self.assertTrue(tiny['thumbnail'])
            self.assertIsNone(tiny['nextOffset'])
            tile=send(dict(op='image',id=602))
            self.assertFalse(tile['thumbnail'])
            self.assertTrue(tile['data']==full['data'], "gallery must start with the best available file")
        stickerpage,sticker=self.browse(group,dict(op='page',kind='sticker'),dict(op='image',id=606))
        self.assertEqual(stickerpage['messages'][0]['id'],606)
        self.assertTrue(base64.b64decode(sticker['data']).startswith(b'GIF'))
        thumb,missing=self.browse(first['id'],dict(op='image',id=1,large=True),dict(op='image',id=2))
        other,other2=self.browse(second['id'],dict(op='image',id=1,large=True),dict(op='image',id=2))
        self.assertTrue(thumb['thumbnail'])
        self.assertIn('reason',missing)
        self.assertFalse(other['thumbnail'])
        self.assertNotEqual(thumb['data'],other['data'])
        self.assertIn('data',other2)
        self.assertEqual(before,files(self.root))
        # A reference to a lost original in Manifest.db must not cause a
        # remaining thumbnail to be advertised as a full image.
        with closing(sqlite3.connect(self.source/'Manifest.db')) as db,db:
            domain,relative = db.execute("SELECT domain,relativePath FROM Files WHERE relativePath LIKE '%/2.pic_thum%'").fetchone()
            db.execute("INSERT INTO Files VALUES(?,?,?,1,NULL)",
                       ("c"*40,domain,relative.rsplit(".",1)[0]+".pic_hd"))
        self.index()
        tile,=self.browse(first['id'],dict(op='image',id=1))
        self.assertTrue(tile['thumbnail'])
        self.assertEqual(tile['data'],thumb['data'])

if __name__ == '__main__':
    unittest.main(verbosity=2)
