"""Smoke-test the actual signed helpers on invented input, independent of host Python."""
import base64
import ctypes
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
import wave
import zipfile
from contextlib import closing

def require(value, message):
    if not value:
        raise AssertionError(message)


def tree(root):
    return {p.relative_to(root): hashlib.sha256(p.read_bytes()).digest()
            for p in root.rglob('*') if p.is_file()}


PUBLIC_DICT = Path('Resources/ThirdParty/WeChatDictionary/5.zdict')
PUBLIC_SHA256 = '6413a19197f497ff9d45b18c5e7c78376b7a1020bcdaec8b5a0e04d03bd21a8c'


def audit(app):
    contents = app/'Contents'
    info = plistlib.loads((contents/'Info.plist').read_bytes())
    require(info['LSMinimumSystemVersion']=='14.0', 'wrong deployment target')
    license_text = (contents/'Resources/LICENSE').read_text(encoding='utf-8').strip()
    require(license_text.startswith('MIT License') and 'WeChatExport contributors' in license_text,
            'missing project license')
    require(license_text in (contents/'Resources/index.html').read_text(encoding='utf-8'),
            'standalone reader must carry its license')
    require(info['CFBundleExecutable']=='WeChatExport', 'unexpected application executable')
    require(info['CFBundleName']==info['CFBundleDisplayName']=='微信聊天导出', 'wrong application name')
    require(info['CFBundleIdentifier']=='local.offline.WeChatExport.LocalMedia', 'unexpected application identifier')
    require((contents/'Resources'/info['CFBundleIconFile']).is_file(), 'missing app icon')
    for locale, title in [('zh-Hans', '微信聊天导出'), ('zh-Hant', '微信聊天匯出'), ('en', 'WeChatExport')]:
        strings = contents/'Resources'/(locale+'.lproj')/'InfoPlist.strings'
        names = plistlib.loads(strings.read_bytes())
        require(names['CFBundleName']==names['CFBundleDisplayName']==title, 'localized application name')
    translations = json.loads((contents/'Resources/Interface.json').read_text(encoding='utf-8'))
    require(translations['开始导出']==['開始匯出', 'Start Export'], 'missing interface translations')
    example = contents/'Resources/Example'
    pages = list(example.rglob('*.html'))
    manifests = {example/'汇总资料（请保留）'/'WeChatExport.json'}
    manifests.update(page.parent/'归档资料（请保留）'/'WeChatExport.json'
                     for page in pages if page.parent != example)
    require(len(manifests)==5 and set(example.rglob('*.json'))==manifests,
            'missing or misplaced WeChatExport manifests in bundled sample')
    require(len(pages)==5 and all('<title>微信聊天导出 · 离线阅读</title>' in page.read_text() and
                                  'id="language"' in page.read_text() for page in pages),
            'application name and language picker in sample readers')
    require(not {'NSLocalNetworkUsageDescription', 'NSBonjourServices'}.intersection(info),
            'offline app should not request local network access or advertise services')
    require(not any(p.is_symlink() or p.suffix.lower() in ('.ipa','.dict','.db','.sqlite')
                    for p in contents.rglob('*')), 'unexpected link or private input')
    resources = list(contents.rglob('*.zdict'))
    if os.environ.get('WX_PUBLIC_DICTIONARY_DIR') or resources:
        require(resources == [contents/PUBLIC_DICT], 'only the approved public resource may be packaged')
        public,=resources
        require(hashlib.sha256(public.read_bytes()).hexdigest()==PUBLIC_SHA256,'dictionary hash')
        for name in ['NOTICE.md','LICENSE-Wepo','LICENSE-OhMyWeChat','dictionary.lock']:
            require((public.parent/name).is_file(), 'dictionary attribution')
        for entry in (public.parent/'dictionary.lock').read_text().splitlines():
            digest, name, _ = entry.split()
            require(name in ('5.zdict','LICENSE-Wepo','LICENSE-OhMyWeChat') and
                    hashlib.sha256((public.parent/name).read_bytes()).hexdigest()==digest,
                    'pinned dictionary or license bytes changed')
    helpers = {p.name for p in (contents/'MacOS').iterdir()}
    require(helpers == {'WeChatExport','WeChatSilk','WeChatEngine','WeChatMedia'}, 'unexpected executable set')
    for module in ('repair_archive.py','enhance_archive.py'):
        require(not (contents/'Resources'/module).exists(), 'maintenance tool in end-user bundle')
    framework = contents/'Frameworks/libzstd.dylib'
    for program in [framework, *((contents/'MacOS')/name for name in helpers)]:
        require(subprocess.check_output(['lipo','-archs',program]).strip()==b'arm64', 'wrong architecture')
        libraries=subprocess.check_output(['otool','-L',program],text=True).splitlines()[1:]
        for row in libraries:
            dep=row.strip().split(' (compatibility')[0]
            require(dep.startswith(('/usr/lib/','/System/Library/')) or
                    (program==framework and dep=='@rpath/libzstd.dylib'), 'nonportable dynamic library')
        require(b'/Users/' not in program.read_bytes(), 'local build path in executable')
    with zipfile.ZipFile(contents/'Resources/stdlib.zip') as archive:
        require(archive.testzip() is None and 'sqlite3/__init__.pyc' in archive.namelist(), 'standard library')
        require(not any(path.startswith(('site-packages/','pip/','socket.','urllib/request.'))
                        for path in archive.namelist()), 'unexpected external module')
    third_party=contents/'Resources/ThirdParty'
    for notice in ['NOTICE.md','sources.lock','Python/LICENSE','Python/license.rst','Python/HACL-LICENSE',
                   'Zstandard/LICENSE','FFmpeg/COPYING.LGPLv2.1','FFmpeg/LICENSE.md','FFmpeg/build-media.sh']:
        require((third_party/notice).is_file() and (third_party/notice).stat().st_size>0,
                'missing third-party materials')
    ffmpeg_source, = (third_party/'FFmpeg').glob('ffmpeg-*.tar.xz')
    pinned = {url.rsplit('/',1)[-1]:digest for digest,url in
              (row.split() for row in (third_party/'sources.lock').read_text().splitlines())}
    require(hashlib.sha256(ffmpeg_source.read_bytes()).hexdigest()==pinned.get(ffmpeg_source.name),
            'bundled FFmpeg source does not match the build inputs')
    main=(contents/'MacOS/WeChatExport').read_bytes()
    require(b'/usr/bin/python' not in main and b'/opt/homebrew/' not in main, 'host Python in GUI')
    media=contents/'MacOS/WeChatMedia'
    terms=subprocess.check_output([media,'-hide_banner','-L'],stderr=subprocess.STDOUT,text=True)
    require('GNU Lesser General Public' in terms and 'version 2.1' in terms, 'unexpected media tool license')
    protocols=subprocess.check_output([media,'-hide_banner','-protocols'],text=True)
    require([v.strip() for v in protocols.splitlines() if v.startswith('  ')]==['pipe','pipe'],
            'converter should accept only pipes')
    print('PASS arm64 dependencies, isolated stdlib and third-party files')


def compressed(library, plain, dictionary=None):
    lib=ctypes.CDLL(str(library))
    lib.ZSTD_compress.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int]
    lib.ZSTD_compress.restype=ctypes.c_size_t
    out=ctypes.create_string_buffer(4096)
    if dictionary is None:
        size=lib.ZSTD_compress(out,len(out),plain,len(plain),3)
    else:
        p,n=ctypes.c_void_p,ctypes.c_size_t
        lib.ZSTD_createCCtx.argtypes=[]
        lib.ZSTD_createCCtx.restype=p
        lib.ZSTD_freeCCtx.argtypes=[p]
        lib.ZSTD_freeCCtx.restype=n
        lib.ZSTD_compress_usingDict.argtypes=[p,p,n,p,n,p,n,ctypes.c_int]
        lib.ZSTD_compress_usingDict.restype=n
        lib.ZSTD_getDictID_fromFrame.argtypes=[p,n]
        lib.ZSTD_getDictID_fromFrame.restype=ctypes.c_uint
        ctx=lib.ZSTD_createCCtx()
        require(ctx,'synthetic Zstd context')
        try:
            size=lib.ZSTD_compress_usingDict(ctx,out,len(out),plain,len(plain),dictionary,len(dictionary),3)
        finally:
            lib.ZSTD_freeCCtx(ctx)
        require(0<size<len(out) and lib.ZSTD_getDictID_fromFrame(out,size)==5,'synthetic frame must require ID 5')
    require(0<size<len(out),'synthetic frame')
    return out.raw[:size]


def media_fixtures():
    yield 'amr', b'#!AMR\n'+(b'\x3c'+bytes(31))*50
    yield 'amr', b'#!AMR-WB\n'+(b'\x04'+bytes(17))*50
    # This FFmpeg runs only on the build host to create synthetic input.
    # The app under test has a separate, pipe-only converter.
    encoder=shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    def render(source, *options):
        return subprocess.check_output([encoder,'-hide_banner','-nostdin','-loglevel','error',
            '-f','lavfi','-i',source,*options,'pipe:1'], timeout=30)
    encoders=subprocess.check_output([encoder,'-hide_banner','-encoders'],text=True)
    if 'libopus' in encoders:
        yield 'ogg',render('sine=frequency=530:duration=1','-ac','1','-ar','24000','-c:a','libopus','-f','ogg')
    if 'libx265' in encoders:
        data=render('color=c=teal:s=128x96:d=1','-frames:v','1','-c:v','libx265',
                    '-x265-params','log-level=error:pools=1','-f','hevc')
        yield 'wxgf',b'wxgf'+bytes(12)+data


def exercise(app, stage):
    # Relocate, then receive JSON from the packaged executable, never from
    # a Python subprocess supplied by the test machine.
    copy=stage/'本地工具 #1 %'/app.name
    shutil.copytree(app,copy)
    contents=copy/'Contents'
    engine=contents/'MacOS/WeChatEngine'
    lib=contents/'Frameworks/libzstd.dylib'
    source=stage/'虚构 %23 #1 数据'
    db=source/'DB/message_1.sqlite'
    db.parent.mkdir(parents=True)
    user='synthetic-person'
    digest=hashlib.md5(user.encode()).hexdigest()
    table='Chat_'+digest
    samples=list(media_fixtures())
    body='合成气泡里的风筝'
    public=contents/PUBLIC_DICT
    bundled=public.read_bytes() if public.is_file() else None
    with closing(sqlite3.connect(db)) as c,c:
        c.execute('CREATE TABLE Friend(userName TEXT, remark TEXT)')
        c.execute('INSERT INTO Friend VALUES(?,?)',(user,'合成会话'))
        c.execute(f'CREATE TABLE {table}(Message BLOB,CreateTime INTEGER,MesLocalID INTEGER,Des INTEGER,Type INTEGER)')
        c.execute(f'INSERT INTO {table} VALUES(?,1700000000,1,1,1)',(compressed(lib,body.encode(),bundled),))
        for i,(kind,payload) in enumerate(samples,2):
            image=kind=='wxgf'
            base=source/('Img' if image else 'Audio')/digest
            base.mkdir(parents=True,exist_ok=True)
            (base/(str(i)+('.pic' if image else '.aud'))).write_bytes(payload)
            c.execute(f'INSERT INTO {table} VALUES(?,?,?,1,?)',
                      ('<msg><img/></msg>' if image else '<msg><voicemsg voicelength="1000"/></msg>',
                       1700000000+i,i,3 if image else 34))
    before=tree(source)
    app_before=tree(copy)
    home=stage/'FreshHome'
    home.mkdir()
    trap=stage/'poison'
    trap.mkdir()
    (trap/'sqlite3.py').write_text('raise RuntimeError("host import")')
    (trap/'sitecustomize.py').write_text('raise RuntimeError("site import")')
    env=dict(HOME=str(home),TMPDIR=str(stage),PATH='/nonexistent',LANG='C',PYTHONHOME=str(trap),
             PYTHONPATH=str(trap),PYTHONUSERBASE=str(trap),PYTHONINSPECT='1',PYTHONTZPATH=str(trap))
    def call(*args,payload='',fail=False):
        result=subprocess.run([engine,*map(str,args)],env=env,cwd=trap,input=payload,capture_output=True,
                              text=True,encoding='utf-8',timeout=35)
        require((result.returncode!=0)==fail,'worker exit status for '+args[0])
        require(str(stage) not in result.stderr and user not in result.stderr,'private data in progress')
        return json.loads(result.stdout)
    # Shipping builds deliberately omit old-export migration commands.
    for retired in ('upgrade','repair','rename','enhance'):
        result=subprocess.run([engine,retired,'--folder',str(stage/'absent')],env=env,cwd=trap,
                              capture_output=True,timeout=10)
        require(result.returncode==2, 'retired command accepted by app')
    print('PASS no migration utilities in shipping bundle')
    status=call('dictionary')
    require(status['ready']==bool(bundled) and status['source']==('bundled' if bundled else 'none'),
            'first launch uses only the selected edition')
    cache=home/'Library/Application Support/WeChatExport/MsgDict-5.dict'
    require(not cache.exists(), 'first launch does not populate a private cache')
    if bundled:
        report=call('diagnose','--source',source,'--all')
        require(report['dictReady'] and report['candidates']==report['recovered']==1 and
                not report['skipped'],'first launch reads actual dictionary frames')
    require(call('verify','--folder',contents/'Resources/Example')['messages']==628,'embedded example')
    index=call('index','--source',source)
    sid=index['sessions'][0]['id']
    requests=[dict(op='page',q='风筝')]
    stream=0
    for i,(kind,_) in enumerate(samples,1):
        if kind=='wxgf':
            requests.append(dict(op='image',id=i,large=True))
        else:
            stream+=1
            requests.extend([dict(op='media',id=i),dict(op='range',stream=stream,offset=0,length=44)])
    payload=''.join(json.dumps(part)+'\n' for part in [[sid],*requests])
    replies=iter(call('browse','--source',source,'--source-token',index['sourceToken'],payload=payload)['responses'])
    require(next(replies)['ready'] and next(replies)['total']==1,'read compressed text')
    for kind,_ in samples:
        if kind=='wxgf':
            require(base64.b64decode(next(replies)['data']).startswith(b'\xff\xd8\xff'),'WXGF preview')
        else:
            media=next(replies)
            require(media['format']=='wav' and media['length']>40000,'in-memory audio')
            require(base64.b64decode(next(replies)['data'])[:4]==b'RIFF','WAV header')
    result=call('export','--source',source,'--output',stage,'--all','--include','text,image,audio',
                '--formats','html,txt','--source-token',index['sourceToken'])
    folder=Path(result['output'])
    require(not result['unreadable'] and not result['missing'] and not result['unsupported'],'conversion')
    require(body in next(folder.glob('*.txt')).read_text(),'text export')
    require(len(list(folder.rglob('*.wav')))==stream,'audio export')
    for path in folder.rglob('*.wav'):
        with wave.open(str(path),'rb') as wav:
            require(wav.getframerate()==24000 and wav.getnchannels()==1 and wav.getnframes()>20000,'PCM export')
    raw=folder/'聊天文件/原始文件'
    require(sorted(p.read_bytes() for p in raw.iterdir())==sorted(data for _,data in samples),'retain originals')
    require(call('verify','--folder',folder)['messages']==len(samples)+1,'standalone checksum')
    require(tree(copy)==app_before and tree(source)==before,'bundle and source never change')
    print('PASS relocated embedded worker, empty PATH, Zstandard, browse/export/verify, media: '+
          ', '.join(kind for kind,_ in samples))
    # A damaged copy must fail closed even when the build host has working
    # Homebrew libraries. Only the disposable, newly copied app is changed.
    if bundled:
        require(not cache.exists(),'view and export must not overwrite the private cache')
        cache.parent.mkdir(parents=True,exist_ok=True)
        cache.write_bytes(b'broken test data')
        require(call('dictionary')['source']=='bundled' and cache.read_bytes()==b'broken test data',
                'invalid user cache must not mask the bundled resource')
        cache.write_bytes(bundled)
        require(call('dictionary')['source']=='imported','previously imported dictionary has priority')
        cache.unlink()
        public.write_bytes(bundled[:-1]+bytes([bundled[-1]^1]))
        require(not call('dictionary')['ready'],'reject a changed resource of the same size')
        damaged=call('diagnose','--source',source,'--all')
        require(damaged['skipped']==1 and not damaged['recovered'],'never claim a corrupted dictionary worked')
        print('PASS bundled ID 5 on first read, no cache writes, user precedence, corrupt resource rejection')
    lib.rename(stage/'held-during-test.dylib')
    failure=call('dictionary')
    require('无法加载' in failure['message'] and not failure['ready'], 'used host library as a fallback')
    (contents/'Resources/stdlib.zip').rename(stage/'held-during-test.zip')
    require('不完整' in call('dictionary',fail=True)['error'], 'missing runtime must be reported')
    print('PASS missing components do not use a host Python or decoder')


if __name__=='__main__':
    package=Path(sys.argv[1]).resolve()
    audit(package)
    with tempfile.TemporaryDirectory(prefix='wx-private-') as temp:
        exercise(package,Path(temp).resolve())
