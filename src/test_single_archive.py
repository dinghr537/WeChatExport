"""End-to-end checks on a generated Finder fixture. No real backups."""
from pathlib import Path
from contextlib import closing, redirect_stderr
import hashlib
import io
import json
import os
import plistlib
import runpy
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().with_name('wechat_txt.py')
DEMO = CLI.parent.parent/'MediaDemo'
SUPPORT = '归档资料（请保留）'
PAGE = '01 打开聊天记录.html'
MEDIA = '聊天文件'
MANIFEST = 'WeChatExport.json'

def snapshot(root):
    return {f.relative_to(root):hashlib.sha256(f.read_bytes()).digest()
            for f in root.rglob('*') if f.is_file()}

@unittest.skipUnless((DEMO/'Info.plist').is_file(), 'build.sh generates MediaDemo')
class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.assertEqual(plistlib.loads((DEMO/'Info.plist').read_bytes())['Unique Identifier'],'SyntheticMediaDemo-v2')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root/'Fixture'
        shutil.copytree(DEMO,self.source)
        self.dest = self.root/'Output'
        self.dest.mkdir()
        rows = self.call('index')['sessions']
        self.group = next(c for c in rows if c['count']==612)
        self.person = next(c for c in rows if c['count']==6)
        self.namesakes = [c for c in rows if c['name']==self.person['name']]
        self.other = next(c for c in rows if c['count']==5 and c not in self.namesakes)

    def call(self, action, *args, selected=None, fail=False):
        proc = subprocess.run([sys.executable,'-I','-B',str(CLI),action,'--source',str(self.source),
                               '--output',str(self.dest),*map(str,args)],
                              input=json.dumps([c['id'] for c in selected]) if selected else None,
                              text=True,capture_output=True,timeout=30,cwd=self.root,
                              env=dict(os.environ,HOME=str(self.root),TMPDIR=str(self.root)))
        self.assertEqual(proc.returncode,1 if fail else 0,action)
        response = json.loads(proc.stdout)
        for secret in [str(self.root),'海边散步队','周末路线','wxid_demo_']:
            self.assertNotIn(secret,proc.stderr+response.get('error',''))
        return response

    def export(self, selected, formats='html,txt', parts='text,image,audio,video,file', extras=('--avatars','--stickers')):
        info = self.call('export','--formats',formats,'--include',parts,*extras,selected=selected)
        path = Path(info['output'])
        self.assertEqual(path.parent,self.dest)
        self.assertEqual(self.call('verify','--folder',path)['mode'],'checksum')
        return path

    def messages(self,path):
        index=json.loads((path/SUPPORT/'index.js').read_text().split('=',1)[1].strip()[:-1])
        self.assertEqual(index['layout'],'single')
        self.assertEqual(len(index['chats']),1)
        chat=index['chats'][0]
        rows=[]
        for i in range(chat['chunks']):
            data=(path/SUPPORT/chat['id']/f'{i}.js').read_text().strip()
            rows+=json.loads(data.split(',',2)[2][:-2])
        self.assertEqual(len(rows),chat['count'])
        for m in rows:
            for key in ('src','raw','avatar','poster'):
                if key in m:self.assertTrue((path/m[key]).is_file(),key)
        return rows

    def test_group_all_formats_and_move(self):
        before=snapshot(self.source)
        path=self.export([self.group])
        self.assertIn('海边散步队',path.name)
        self.assertIn('群聊',path.name)
        self.assertEqual({f.name for f in path.iterdir()},{PAGE,SUPPORT,MEDIA,'02 海边散步队 · 文字记录.txt'})
        self.assertTrue((path/SUPPORT/MANIFEST).is_file())
        self.assertIn(SUPPORT+'/index.js',(path/PAGE).read_text())
        rows=self.messages(path)
        self.assertEqual(len(rows),612)
        transcript=next(path.glob('*.txt')).read_text()
        for i,category in ((602,'图片'),(605,'视频'),(607,'语音'),(609,'附件'),(606,'表情包')):
            name=rows[i]['src']
            self.assertTrue(name.startswith(f'{MEDIA}/{category}/'))
            self.assertIn(name,transcript)
            self.assertNotIn(self.group['id'],name)
            self.assertIn('2026-11-',name)
        self.assertIn('周末路线.txt',rows[609]['src'])
        self.assertIn('3秒',rows[607]['src'])
        self.assertTrue(rows[605]['poster'].startswith(SUPPORT+'/'))
        self.assertEqual(len(list((path/MEDIA/'视频').iterdir())),1)
        moved=self.root/'搬动后一份 # 100%'
        shutil.copytree(path,moved)
        self.call('verify','--folder',moved)
        (moved/rows[609]['src']).rename(moved/'renamed.txt')
        self.call('verify','--folder',moved,fail=True)
        self.assertEqual(snapshot(self.source),before)

    def test_single_defaults_and_text_only(self):
        p=self.export([self.person],parts='text')
        self.assertIn('单聊',p.name)
        self.assertFalse((p/MEDIA).exists())
        p=self.export([self.person],parts='image',extras=())
        self.assertEqual([d.name for d in (p/MEDIA).iterdir()],['图片'])
        self.assertIn('缩略图',self.messages(p)[0]['src'])
        simple=self.export([self.person],'txt','text',())
        self.assertEqual({f.name for f in simple.iterdir()},{SUPPORT,'林晓 · 文字记录.txt'})
        self.assertFalse((simple/PAGE).exists())
        self.call('upgrade','--folder',simple,fail=True)
        p=self.export([self.group],'txt',extras=())
        self.assertIn(f'{MEDIA}/附件/',next(p.glob('*.txt')).read_text())
        self.assertFalse((p/PAGE).exists())

    def test_explicit_classic_layouts(self):
        for selection in ([self.group],self.namesakes):
            extra=('--layout','classic')
            p=self.export(selection,extras=extra)
            self.assertTrue((p/'data/index.js').is_file() and (p/'index.html').is_file() and (p/MANIFEST).is_file())
            self.assertFalse((p/PAGE).exists())
            self.assertEqual(len(list(p.glob('*.txt'))),len(selection))

    def test_multi_chat_has_a_single_shared_catalog_and_standalone_children(self):
        before=snapshot(self.source)
        path=self.export([self.group,*self.namesakes])
        self.assertTrue((path/'01 打开全部聊天记录.html').is_file())
        self.assertFalse(list(path.glob('*.txt')))
        self.assertFalse((path/'media').exists())
        index=json.loads((path/'汇总资料（请保留）/index.js').read_text().split('=',1)[1].strip()[:-1])
        self.assertEqual(index['layout'],'batch')
        self.assertEqual(len(index['chats']),3)
        self.assertEqual(len({c['folder'] for c in index['chats']}),3)
        self.assertEqual({c['folder'] for c in index['chats'] if c['name']=='林晓'},
                         {'林晓 · 账号 1 · 单聊','林晓 · 账号 2 · 单聊'})
        self.assertEqual(len(list(path.rglob('*.js'))),1+3+4)
        for c in index['chats']:
            self.assertIn(c['name'],c['folder'])
            self.assertNotIn(c['id'],c['folder'])
            child=path/c['folder']
            self.assertEqual(child.parent,path)
            self.assertTrue((child/PAGE).is_file())
            self.assertEqual(len(list(child.glob('*.txt'))),1)
            doc=json.loads((child/SUPPORT/'index.js').read_text().split('=',1)[1].strip()[:-1])
            self.assertEqual(doc['chats'],[{k:v for k,v in c.items() if k!='folder'}])
            self.assertEqual(len(self.messages(child)),c['count'])
            self.assertEqual(self.call('verify','--folder',child)['chats'],1)
            if c['count']==612:
                shutil.copytree(child,self.root/'单独复制的群')
            else:
                self.assertNotIn('蓝莓灯塔',next(child.glob('*.txt')).read_text())
        self.assertEqual(self.call('verify','--folder',self.root/'单独复制的群')['messages'],612)
        self.assertEqual(snapshot(self.source),before)

    def test_filtered_batch_remains_a_batch_and_txt_has_no_viewer(self):
        partial_batch=self.export([self.group,self.person],parts='audio',extras=())
        self.assertTrue((partial_batch/'01 打开全部聊天记录.html').is_file())
        self.assertEqual(len(list(partial_batch.glob('*/'+PAGE))),1)
        plain=self.export(self.namesakes,'txt','text',())
        self.assertFalse(list(plain.rglob('*.html')))
        self.assertFalse(list(plain.rglob('*.js')))
        self.assertEqual(len(list(plain.glob('*/*.txt'))),2)
        self.assertEqual(len(list(plain.rglob(MANIFEST))),3)
        self.assertEqual(self.call('verify','--folder',plain)['chats'],2)
        self.call('upgrade','--folder',plain,fail=True)

    def test_same_second_same_title_and_reserved_characters(self):
        self.source=self.root/'Raw'
        db=self.source/'DB'/'message.sqlite'
        db.parent.mkdir(parents=True)
        user="solo"
        uid=hashlib.md5(user.encode()).hexdigest()
        files=self.source/'OpenData'/uid
        files.mkdir(parents=True)
        with closing(sqlite3.connect(db)) as connection,connection:
            connection.execute("CREATE TABLE Friend(userName TEXT,remark TEXT)")
            connection.execute("INSERT INTO Friend VALUES(?,?)",(user,"CON.txt"))
            connection.execute(f"CREATE TABLE Chat_{uid}(Message TEXT,CreateTime INTEGER,Des INTEGER,Type INTEGER,MesLocalID INTEGER)")
            for i in range(1,4):
                title="周末路线.txt" if i<3 else "../%2e/文档#1?.txt"
                payload=f"<msg><appmsg><title>{title}</title><type>6</type><appattach><fileext>txt</fileext></appattach></appmsg></msg>"
                connection.execute(f"INSERT INTO Chat_{uid} VALUES(?,1700000000,1,49,?)",(payload,i))
                (files/f"{i}.txt").write_text(f"sample-{i}")
        before=snapshot(self.source)
        path=self.export(self.call('index')['sessions'],parts='text,file',extras=())
        rows=self.messages(path)
        self.assertEqual(len({r['src'] for r in rows}),3)
        self.assertTrue(all(r['src'].endswith('周末路线.txt') for r in rows[:2]))
        self.assertEqual([(path/r['src']).read_text() for r in rows],['sample-1','sample-2','sample-3'])
        for row in rows:
            self.assertEqual((path/row['src']).parent,path/MEDIA/'附件')
            self.assertFalse(any(c in row['src'] for c in '#%?'))
        self.assertEqual(snapshot(self.source),before)

    def test_interrupted_batch_preserves_complete_child_and_outer_marker(self):
        api=runpy.run_path(str(CLI))
        self.addCleanup(api['decoder'].close)
        before=snapshot(self.source)
        args=[str(CLI),'export','--all','--source',str(self.source),'--output',str(self.dest),
              '--formats','html,txt','--include','text']
        def stop(phase):
            if phase.startswith('正在导出 2/'):
                raise api['ExportCancelled']
        with patch.object(sys,'argv',args),patch.dict(api['run'].__globals__,log=stop), \
                patch.object(api['control'],'progress_due',return_value=True),self.assertRaises(api['ExportCancelled']):
            api['run']()
        partial,=self.dest.iterdir()
        self.assertTrue((partial/'未完成.partial').is_file())
        self.assertFalse((partial/'01 打开全部聊天记录.html').exists())
        self.call('verify','--folder',partial,fail=True)
        completed,=partial.glob('*/'+PAGE)
        self.assertEqual(self.call('verify','--folder',completed.parent)['chats'],1)
        self.assertFalse(list(completed.parent.rglob('*.partial')))
        prior=snapshot(partial)
        done=self.export([self.group,self.person])
        self.assertNotEqual(done,partial)
        self.assertEqual(snapshot(partial),prior)
        self.assertEqual(snapshot(self.source),before)

    def test_single_interruption_and_retry(self):
        api=runpy.run_path(str(CLI))
        self.addCleanup(api['decoder'].close)
        before=snapshot(self.source)
        cmd=[str(CLI),'export','--id',self.group['id'],'--source',str(self.source),
             '--output',str(self.dest),'--formats','html,txt','--include','text,image,audio,video,file']
        with patch.object(sys,'argv',cmd),redirect_stderr(io.StringIO()), \
                patch.object(api['integrity'],'seal',side_effect=api['ExportCancelled']), \
                self.assertRaises(api['ExportCancelled']):
            api['run']()
        partial,=self.dest.iterdir()
        self.assertTrue((partial/'未完成.partial').is_file())
        self.assertTrue((partial/PAGE).is_file())
        self.assertTrue(list((partial/MEDIA/'附件').glob('*.txt')))
        self.assertFalse((partial/SUPPORT/MANIFEST).exists())
        saved=snapshot(partial)
        self.call('verify','--folder',partial,fail=True)
        completed=self.export([self.group],extras=())
        self.assertNotEqual(completed,partial)
        self.assertEqual(saved,snapshot(partial))
        self.assertEqual(snapshot(self.source),before)

    def test_batch_move_missing_files_and_parent_protection(self):
        path=self.export([self.group,self.person])
        root=self.root/'改名搬走 100% #1'
        path.rename(root)
        self.assertEqual(self.call('verify','--folder',root)['messages'],618)
        group=next(root.glob('海边散步队*'))
        other=next(root.glob('林晓*'))
        for dest in [root,root/'汇总资料（请保留）',group,group/MEDIA]:
            self.call('export','--output',dest,selected=[self.person],fail=True)
        self.call('enhance','--folder',other,'--avatars',fail=True)
        moved=group.rename(self.root/'单独带走')
        self.assertEqual(self.call('verify','--folder',moved)['messages'],612)
        self.call('verify','--folder',root,fail=True)
        moved.rename(group)
        (group/'.DS_Store').write_bytes(b'finder')
        (root/'._manifest').touch()
        self.call('verify','--folder',root)
        target=next(group.rglob('*.mp4'))
        target.write_bytes(b'X'*target.stat().st_size)
        for action in ['verify','repair','enhance','upgrade']:
            self.call(action,'--folder',root,'--avatars',fail=True)
        self.assertEqual(self.call('verify','--folder',other)['chats'],1)
        target.unlink()
        target.symlink_to(other/PAGE)
        self.call('verify','--folder',root,fail=True)

    def test_batch_maintenance_is_independent_and_rebuilds_overview(self):
        p=self.export([self.group,*self.namesakes],extras=())
        orig=snapshot(p)
        self.assertEqual(self.call('upgrade','--folder',p)['mode'],'current')
        self.assertEqual(self.call('repair','--folder',p)['outputs'],[])
        info=self.call('enhance','--folder',p,'--avatars','--stickers')
        copy=Path(info['outputs'][0])
        self.assertNotEqual(copy,p)
        self.assertEqual(info['stats'][0]['stickers'],1)
        self.assertEqual(self.call('verify','--folder',copy)['chats'],3)
        for child in copy.glob('*/'+PAGE):
            self.assertEqual(self.call('verify','--folder',child.parent)['chats'],1)
        self.assertIn('表情包',self.messages(next(copy.glob('海边散步队*')))[606]['src'])
        self.assertEqual(snapshot(p),orig)
        for bad in [p/'汇总资料（请保留）'/MANIFEST,next(p.glob('*/'+SUPPORT+'/'+MANIFEST))]:
            renamed=bad.rename(self.root/'临时移走')
            self.call('verify','--folder',p,fail=True)
            renamed.rename(bad)
        self.assertEqual(snapshot(p),orig)

    def test_upgrade_repairs_outdated_child_and_quote_only_on_copies(self):
        # Export a deterministic, synthetic previous reader and old-style
        # reference. No modification or resealing of a finished archive.
        api=runpy.run_path(str(CLI))
        self.addCleanup(api['decoder'].close)
        write=api['write_reader']
        render=api['rendered_message']
        def old_reader(path,layout):
            if layout.single and '海边散步队' in path.name:
                (path/layout.entry).write_text('<p>legacy</p>')
            else:
                write(path,layout)
        def old_quote(*args):
            who,label,text,err=render(*args)
            if text.startswith('[引用] ') and text.endswith('引用内容：[图片]'):
                text=text[:-4]+'<msg><img /></msg>'
            return who,label,text,err
        args=[str(CLI),'export','--all','--source',str(self.source),'--output',str(self.dest),
              '--formats','html,txt','--include','text,image']
        with patch.object(sys,'argv',args),patch.dict(api['run'].__globals__,write_reader=old_reader,
                rendered_message=old_quote),patch.object(api['batch_archive'],'_clone_reader',return_value=False), \
                redirect_stderr(io.StringIO()):
            p=Path(api['run']()['output'])
        snapshot_before=snapshot(p)
        update=self.call('upgrade','--folder',p)
        self.assertEqual(update['mode'],'upgraded')
        upgraded=Path(update['outputs'][0])
        self.assertEqual(self.call('verify','--folder',upgraded)['messages'],628)
        self.assertEqual(self.call('upgrade','--folder',upgraded)['mode'],'current')
        fix=self.call('repair','--folder',p)
        self.assertGreater(fix['fixed'],0)
        repaired=Path(fix['outputs'][0])
        self.assertEqual(self.call('verify','--folder',repaired)['messages'],628)
        self.assertEqual(len(list(repaired.glob('*/'+PAGE))),4)
        self.assertIn('引用内容：[图片]',next(repaired.glob('海边散步队*/*.txt')).read_text())
        self.assertEqual(snapshot(p),snapshot_before)

    def test_copy_tools_and_manifest(self):
        path=self.export([self.group],extras=())
        initial=snapshot(path)
        self.assertEqual(self.call('upgrade','--folder',path)['mode'],'current')
        self.assertEqual(self.call('repair','--folder',path)['outputs'],[])
        copy=Path(self.call('enhance','--avatars','--stickers','--folder',path)['outputs'][0])
        self.call('verify','--folder',copy)
        self.assertTrue((copy/PAGE).is_file())
        rows=self.messages(copy)
        self.assertIn('表情包',rows[606]['src'])
        self.assertEqual(snapshot(path),initial)
        self.call('export','--output',path/MEDIA,selected=[self.group],fail=True)
        (path/SUPPORT/MANIFEST).unlink()
        for cmd in ['verify','upgrade','repair','enhance']:
            self.call(cmd,'--folder',path,'--avatars',fail=True)

if __name__=='__main__':
    unittest.main(verbosity=2)
