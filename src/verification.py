from pathlib import Path
import subprocess,sys,json,sqlite3,tempfile,shutil,wave,hashlib,runpy
program=Path(sys.argv[1]).resolve()
folder=Path(__file__).resolve().parent
sample=folder.parent/'MediaDemo'
ins=runpy.run_path(str(program))
assert ins["SILK"].is_file()
with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    backup=root/'fixture'
    shutil.copytree(sample,backup)
    with sqlite3.connect(backup/'Manifest.db') as db:
        fid,=db.execute("select fileID from Files where relativePath like '%/Audio/%/3.aud'").fetchone()
    aud=backup/fid[:2]/fid
    def run(parts,formats='html'):
        res=subprocess.run([sys.executable,'-I','-B',str(program),'export','--include',parts,'--formats',formats,'--source',str(backup),'--output',str(root),'--all'],text=True,capture_output=True)
        data=json.loads(res.stdout)
        assert res.returncode==0,data
        out=Path(data['output'])
        assert not list(out.rglob('*.partial'))
        return out,data
    for suffix in ('1','2','5'):
        aud.write_bytes((folder.parent/'silk'/('tone-'+suffix+'.silk')).read_bytes())
        out,data=run('audio')
        assert data['chats']==2 and data['messages']==2 and data['media']==2 and data['unsupported']==0
        assert not list(out.rglob('*.txt')) and not list(out.rglob('*.mp4'))
        wav,=out.rglob('*.wav')
        with wave.open(str(wav),'rb') as w:
            assert w.getnchannels()==1 and w.getframerate()==24000 and w.getnframes()==24000
        raw,=out.rglob('*.silk')
        assert raw.read_bytes()==aud.read_bytes()
        assert all('蓝莓灯塔' not in p.read_text() for p in out.rglob("*.js"))
    print("PASS SILK -> PCM/WAV + original, missing-file checks, audio only")
    aud.write_bytes(b'\x02#!SILK_V3\x00\x73')
    out,data=run('audio')
    assert data['unsupported']==1 and not list(out.rglob('*.wav'))
    assert next(out.rglob('*.silk')).read_bytes()==aud.read_bytes()
    print('PASS invalid SILK preserved and labelled')
    out,data=run('text')
    assert not (out/'media').exists() and data['messages']==628 and data['media']==0
    out,data=run('image','txt')
    assert not (out/'data').exists() and not (out/'index.html').exists() and not list(out.rglob('*.mp3')) and data['media']==4
    assert len(list(out.glob('*/*.txt')))==data['chats']
    assert '蓝莓灯塔' not in ''.join(f.read_text() for f in out.glob('*/*.txt'))
    print('PASS text only, image only + TXT, no unintended media or messages')
    msg='</script>\u2028\u2029\nalert()//<img src=x>'
    assert json.loads(ins['js_data'](msg))==msg and '<' not in ins['js_data'](msg)
    print('PASS JS special characters')

