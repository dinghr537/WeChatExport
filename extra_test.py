import runpy,sys,sqlite3,tempfile,shutil,subprocess,json,ctypes,hashlib
from pathlib import Path
program=Path(sys.argv[1]).absolute()
code=runpy.run_path(str(program))
def run(action,src,dst,ids=None,other=()):
    args=[sys.executable,'-I','-B',str(program),action,'--source',str(src),'--output',str(dst),*other]
    res=subprocess.run(args,input=json.dumps(ids),text=True,capture_output=True,timeout=20)
    if not res.stdout: raise RuntimeError(res.stderr)
    return json.loads(res.stdout) if action!='list' else res.stdout
with tempfile.TemporaryDirectory() as directory:
    z=code['zstdlib']()
    assert z
    z.ZSTD_compress.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int]
    z.ZSTD_compress.restype=ctypes.c_size_t
    def compressed(s):
        chunk=s.encode(); buf=ctypes.create_string_buffer(256)
        n=z.ZSTD_compress(buf,256,chunk,len(chunk),3)
        return buf.raw[:n]
    parent=Path(directory); source=parent/'DB';source.mkdir()
    p=source/'message_2.sqlite'
    u='123@chatroom'
    tbl='Chat_'+hashlib.md5(u.encode()).hexdigest()
    db=sqlite3.connect(str(p));db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA wal_autocheckpoint=0')
    db.execute('CREATE TABLE Friend(userName TEXT,remark TEXT,nickName TEXT,alias TEXT)')
    db.execute('INSERT INTO Friend VALUES(?,?,?,?)',(u,'群一/不写入子目录','第二个名字','groupalias'))
    db.execute('INSERT INTO Friend VALUES(?,?,?,?)',('wxid_alice','测试群成员','Alice','abc'))
    db.execute('CREATE TABLE '+tbl+' (Message blob, CreateTime INTEGER,Des INTEGER, Type INTEGER)')
    db.execute('INSERT INTO '+tbl+' VALUES(?,?,?,?)',(compressed('wxid_alice:\n压缩正文🧭'),1710000000,1,1))
    db.execute('INSERT INTO '+tbl+' VALUES(?,?,?,?)',('其他:\n还在日志',1710000001,0,1))
    db.execute('INSERT INTO '+tbl+' VALUES(?,?,?,?)',('wxid_alice:\n<msg><appmsg><type>57</type><title>引用回复</title><refermsg><content>test123</content></refermsg></appmsg></msg>',1710000002,1,49))
    db.commit()
    assert Path(str(p)+'-wal').is_file()
    def snapshot():return [(x.name,x.stat().st_mtime_ns,hashlib.sha256(x.read_bytes()).hexdigest()) for x in sorted(source.iterdir())]
    before=snapshot()
    rows=run('index',source,parent)['sessions']
    assert rows[0]['kind']=='group' and rows[0]['count']==3
    k=rows[0]['id']
    assert k in run('list',source,parent,other=('--search','第二个名字'))
    assert 'error' in run('export',source,parent,ids=[])
    assert 'error' in run('export',source,source,ids=[k])
    assert 'error' in run('export',source,parent,ids=['a'*12+'.'+'0'*32])
    out=run('export',source,parent,ids=[k])
    assert out['messages']==3 and out['unreadable']==0,out
    txt=next(Path(out['output']).glob('*.txt')).read_text()
    for needle in ['测试群成员','压缩正文🧭','其他:\n还在日志','引用回复','test123']:assert needle in txt,needle
    assert snapshot()==before
    db.close()
    print('PASS WAL-only rows, Zstandard, reply, original DB untouched, group sender, special file names')
    print('PASS searchable alias, empty/invalid selection and output in source refused')
    orig=shutil.disk_usage
    try:
        shutil.disk_usage=lambda p: type('Space',(),{'free':10_000_000_000})
        try: code['guard'](source);raise AssertionError('low space')
        except code['Problem']:pass
    finally:shutil.disk_usage=orig
    print('PASS 10 GB disk guard')

