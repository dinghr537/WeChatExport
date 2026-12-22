"""Synthetic source only. Check exact matches, local copies and absence of fallback requests."""
import base64,hashlib,json,re,shutil,sqlite3,subprocess,sys,tempfile
from pathlib import Path
src=Path(__file__).resolve().parent
page=(src/'index.html').read_text()
digest=base64.b64encode(hashlib.sha256(page.split('<script>')[1].split('</script>')[0].encode()).digest()).decode()
assert "'sha256-"+digest+"'" in page
assert all(v in page for v in ("default-src 'none'","img-src file:;","media-src file:;","script-src file: "))
assert not re.search(r'\b(?:fetch|WebSocket|EventSource|sendBeacon|XMLHttpRequest|importScripts)\s*\(',page)
def snapshot(path):
    return {p.relative_to(path):hashlib.sha256(p.read_bytes()).digest() for p in path.rglob('*') if p.is_file()}
def js(folder):return ''.join(p.read_text() for p in folder.rglob('*.js'))
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    sample=root/'copy'
    shutil.copytree(src.parent/'MediaDemo',sample)
    def run(cmd,*args,ok=True):
        p=subprocess.run([sys.executable,'-IB',str(src/'wechat_txt.py'),cmd,'--source',str(sample),'--output',tmp,*map(str,args)],capture_output=True,text=True)
        result=json.loads(p.stdout)
        assert (p.returncode==0)==ok,result
        return result
    with sqlite3.connect(sample/'Manifest.db') as db:
        fid,=db.execute("SELECT fileID FROM Files WHERE relativePath LIKE '%/Emoticon/%.gif'").fetchone()
    sticker=sample/fid[:2]/fid
    flags=['--avatars','--stickers']
    # Keep a classic fixture for the pre-manifest downgrade below.
    original=Path(run('export','--all','--formats','html,txt','--layout','classic')['output'])
    before=snapshot(original)
    backup=snapshot(sample)
    assert not (original/'media').exists()
    a=run('enhance','--folder',original,*flags)
    dest=Path(a['outputs'][0])
    assert a['stats']==[dict(avatars=7,chatAvatars=4,chats=4,groupAvatars=2,stickers=1,stickerMessages=1)],a
    assert snapshot(original)==before and snapshot(sample)==backup
    assert {p.name:p.read_bytes() for p in dest.glob('*.txt')}=={p.name:p.read_bytes() for p in original.glob('*.txt')}
    assert next((dest/'media/stickers').iterdir()).read_bytes()==sticker.read_bytes()
    found=[]
    for chunk in (dest/'data').glob('*/*.js'):
        rows=json.loads(chunk.read_text().strip()[:-2].split(',',2)[2])
        found.extend(m for m in rows if m.get('k')=='sticker' and m.get('src'))
    assert len(found)==1 and found[0]['src'].startswith('media/stickers/') and 'missing' not in found[0]
    assert run('verify','--folder',dest)['mode']=='checksum'
    # Reject a changed media file even when its name and byte count stay the same.
    damaged=root/'damaged'
    shutil.copytree(dest,damaged)
    changed=next((damaged/'media/stickers').iterdir())
    changed.write_bytes(bytes(changed.stat().st_size))
    run('verify','--folder',damaged,ok=False)
    run('enhance','--folder',damaged,*flags,ok=False)
    one=run('export','--all','--include','','--formats','html,txt','--stickers','--layout','classic')
    assert one['messages']==1 and one['chats']==1 and 'media/stickers/' in next(Path(one['output']).glob('*.txt')).read_text()
    filtered=run('enhance','--folder',one['output'],*flags)
    assert filtered['stats'][0]['stickers']==1 and filtered['stats'][0]['stickerMessages']==1
    assert run('verify','--folder',filtered['outputs'][0])['messages']==1
    # The older format had no source digest. A label or emoji placeholder
    # alone cannot establish which sender or sticker should be added.
    legacy=root/'legacy'
    shutil.copytree(original,legacy)
    (legacy/'WeChatExport.json').unlink()
    index=legacy/'data/index.js'
    doc=json.loads(index.read_text().split('=',1)[1].strip()[:-1])
    for field in ('integrityVersion','sourceSalt','sourceIssues','unreadable','missing'):
        doc.pop(field,None)
    for chat in doc['chats']:chat.pop('sourceDigest',None)
    index.write_text('window.WXIndex='+json.dumps(doc)+';\n')
    upgraded=run('enhance','--folder',legacy,*flags)
    assert upgraded['uncertain']>0 and upgraded['stats'][0]['stickers']==0
    assert not (Path(upgraded['outputs'][0])/'media/stickers').exists()
    # A valid different image under the original digest name must not match.
    sticker.write_bytes(next((dest/'media/avatars').iterdir()).read_bytes())
    old=snapshot(dest)
    b=run('enhance','--folder',original,*flags)
    other=Path(b['outputs'][0])
    assert other!=dest and snapshot(dest)==old and snapshot(original)==before
    assert b['stats'][0]['stickers']==0 and '备份中未找到表情原图' in js(other)
    assert not (other/'media/stickers').exists()
    (original/'symlink').symlink_to(sticker)
    run('enhance','--folder',original,*flags,ok=False)
    print('PASS offline CSP, same-backup enhancement, TXT unchanged, sticker-only export, digest mismatch, collision and symlink refusal')
