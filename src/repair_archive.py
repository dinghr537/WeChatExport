"""Make a separate readable copy of a v2 HTML archive. Never run archive JavaScript."""
import ctypes
import itertools
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

def _copy_media(src,dest,api):
    guard=api['guard']
    if src.is_symlink():raise ValueError('不能复制符号链接。')
    if not src.is_dir():return
    if sys.platform=='darwin':
        lib=ctypes.CDLL(None,use_errno=True)
        if hasattr(lib,'clonefile'):
            clone=lib.clonefile
            clone.argtypes=ctypes.c_char_p,ctypes.c_char_p,ctypes.c_int
            clone.restype=ctypes.c_int
            guard(dest.parent)
            if clone(os.fsencode(src),os.fsencode(dest),1)==0:
                guard(dest.parent)
                return
            if dest.exists():raise ValueError('无法安全复制媒体目录。')
    # Other filesystems, including external drives, might not support cloning.
    def copy(a,b):
        before=Path(a).lstat()
        guard(dest.parent,before.st_size)
        api['copy_bytes'](Path(a),Path(b),before)
        return b
    # Never follow a link that appears after preflight. seal() will reject it.
    shutil.copytree(src,dest,symlinks=True,copy_function=copy)

def copy_assets(path,out,layout,api):
    _copy_media(path/layout.media,out/layout.media,api)
    if layout.single:
        for role in ('avatar','poster'):
            area=Path(*layout.area(None,role))
            _copy_media(path/area,out/area,api)

_ROW=re.compile(r'^\[(?:[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}|时间未知)\] ([^\r\n]{1,180}?)  ')


def _write_txt(src,dst,changes,expected,api):
    # An ordinary typed message may contain exactly the same text as a
    # generated reference. Match its row number and speaker too; ambiguous
    # message boundaries are a reason to reject the copy, not to guess.
    change=next(changes,None)
    if change is None:
        api['save_copy'](src,dst)
        return 0
    fixed=ordinal=0
    mismatch=api['integrity'].CheckFailed('TXT 与网页中的消息无法逐条对应。请选同一次导出的完整归档。')
    before=src.lstat()
    api['guard'](dst.parent,before.st_size)
    buffer=bytearray()
    with os.fdopen(os.open(src,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK),'r',encoding='utf-8',newline='') as inp,dst.open('xb') as out:
        api['check_source'](before,os.fstat(inp.fileno()))
        for line in iter(inp.readline,''):
            header=_ROW.match(line)
            if header:ordinal+=1
            if header and change is not None and ordinal==change[0]:
                _,speaker,old,new=change
                who=header[1]
                if who!=speaker and re.sub(r' \([a-zA-Z0-9_.@-]{2,128}\)$','',who)!=speaker:
                    raise mismatch
                first,_,tail=old.partition('\n')
                if line[header.end():]!=first+'\n' or inp.read(len(tail)+1)!=tail+'\n':
                    raise mismatch
                line=header[0]+new+'\n'
                fixed+=1
                change=next(changes,None)
            buffer.extend(line.encode('utf-8'))
            if len(buffer)>=256*1024:api['flush_transcript'](dst.parent,out,buffer)
        api['flush_transcript'](dst.parent,out,buffer)
    api['check_source'](before,src.lstat())
    if change is not None or ordinal!=expected:raise mismatch
    return fixed


def _repair_chunks(path,chat,dest,media_filter,api):
    """Yield corrections in transcript order instead of retaining all old XML."""
    count=0
    quotes=api['quotes']
    for i in range(chat['chunks']):
        rows=api['integrity'].read_chunk(path,chat,i,api['naming'],media_filter)
        for ordinal,m in enumerate(rows,count+1):
            old=m['text']
            new=quotes.repair(old,m.get('k'))
            if new!=old:
                m['text']=new
                yield ordinal,m['who'],old,new
            quote=quotes.structured(new,m.get('k'))
            if quote:m['quote']=quote
        count+=len(rows)
        if i+1==chat['chunks']:
            chat['preview']=api['clean'](rows[-1]['text'][:160],85)
        api['emit_chunk'](dest,chat['id'],i,rows)
    if count!=chat['count']:raise ValueError('消息条数与索引不符。')

def _dest(path,stage,naming,description='引用已修复'):
    for i in itertools.count(1):
        end=' · '+description+('' if i==1 else f'（{i}）')
        candidate=path.with_name(naming._fit(path.name,220-len(end.encode()))+end)
        try:
            naming._rename_exclusive(stage,candidate)
            return candidate
        except FileExistsError:continue

def _current(path,layout,template):
    reader=layout.reader(template)
    with os.fdopen(os.open(path/layout.entry,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        return f.read(len(reader)+1)==reader


def _copy_reader(src,out,index,summary,api,first):
    naming,integrity=api['naming'],api['integrity']
    layout=naming.layout_for(src)
    (out/layout.data).mkdir(mode=0o700)
    for chat in index['chats']:
        sid=chat['id']
        dest=out/layout.data/sid
        dest.mkdir(mode=0o700)
        for part in range(chat['chunks']):
            api['control'].check()
            rows=integrity.read_chunk(src,chat,part,naming,index.get('mediaFilter'))
            api['emit_chunk'](dest,sid,part,rows)
    for text in integrity.txt_files(src):
        api['control'].check()
        api['save_copy'](text,out/text.name)
    copy_assets(src,out,layout,api)
    api['batch_archive'].publish(out,index,summary,api,first)


def upgrade(folders,api):
    """Replace only the reader in an independent copy. Never run old HTML or JS."""
    if not folders or len(folders)!=1:
        raise api['Problem']('请一次选择一份包含离线网页的完整导出文件夹。')
    integrity,naming=api['integrity'],api['naming']
    control=api['control']
    try:
        path=integrity.archive_path(folders[0],api)
        api['log']('正在检查旧网页、消息和媒体文件…')
        layout=naming.layout_for(path)
        manifest=path/layout.manifest
        had_manifest=not manifest.parent.is_symlink() and manifest.is_file()
        _,_,parts=integrity.documents(path,api)
        template=api['RESOURCE']/'index.html'
        same=_current(path,layout,template)
        if same and layout.batch:
            for child,_,_ in parts:
                control.check()
                if not _current(child,naming.SINGLE,template):
                    same=False
                    break
        if same:
            integrity.check_chunks(parts,api)
            return dict(mode='current',outputs=[],message=f'这份网页已是当前版本。双击原文件夹里的「{layout.entry}」即可搜索和看图。')
        api['check_destination'](path.parent)
        api['guard'](path.parent)
        with tempfile.TemporaryDirectory(prefix='.wx-reader-',dir=str(path.parent)) as td:
            out=Path(td)/'archive'
            batch=api['batch_archive']
            first=batch.first_output(path,out,parts)
            for number,(src,dest,doc,meta) in enumerate(batch.destinations(path,out,parts),1):
                control.check()
                if number==1 or control.progress_due():
                    api['log'](f"正在复制聊天记录和媒体 · 第 {number}/{len(parts)} 份")
                _copy_reader(src,dest,doc,meta,api,first)
            if layout.batch:batch.finish(out,parts,api)
            if manifest.is_file()!=had_manifest or (path/integrity.MARKER).exists():
                raise integrity.CheckFailed('读取期间原归档发生变化，请等复制完成后重试。')
            control.check()
            dest=_dest(path,out,naming,'新版网页')
            control.record_copy(dest)
        warning='' if had_manifest else '旧版没有校验清单，仅能检查文件结构。'
        return dict(mode='upgraded',outputs=[str(dest)],message=f'已在原文件夹旁生成「新版网页」副本，原件未改动。打开副本里的「{layout.entry}」即可搜索和看图。'+warning)
    except integrity.CheckFailed as exc:
        raise api['Problem'](str(exc)) from None
    except OSError:
        raise api['Problem']('无法读取网页或保存副本。请检查磁盘连接、可用空间和文件夹权限。') from None
    except (ValueError,TypeError,KeyError,IndexError,RecursionError,OverflowError):
        raise api['Problem']('旧网页的消息或文件不完整，无法生成新版副本。请检查原归档。') from None

def _repair_text(path,out,idx,summary,api):
    naming,integrity=api['naming'],api['integrity']
    layout=naming.layout_for(path)
    text_files={}
    for txt in integrity.txt_files(path):
        with txt.open('r',encoding='utf-8') as stream:
            header=tuple(stream.readline(4096).rstrip('\n') for _ in range(3))
        if header[0].startswith('会话  ') and header[1].startswith('标识  ') and header[2].startswith('账号  '):
            text_files.setdefault(header,[]).append(txt)
        else:
            raise integrity.CheckFailed('随附的 TXT 文件缺少原始会话信息。请选完整的网页归档。')
    fixed=0
    (out/layout.data).mkdir(mode=0o700)
    for row in idx['chats']:
        sid=row['id']
        header=('会话  '+row['name'],'标识  '+row.get('user',''),'账号  '+row.get('account',''))
        files=text_files.pop(header,[])
        if summary['txt'] and len(files)!=1:
            raise integrity.CheckFailed('TXT 文件与网页会话无法一一对应。请选同一次导出的完整归档。')
        dest=out/layout.data/sid
        dest.mkdir(mode=0o700)
        changes=_repair_chunks(path,row,dest,idx.get('mediaFilter'),api)
        if files:
            fixed+=_write_txt(files[0],out/files[0].name,changes,row['count'],api)
        else:
            fixed+=sum(1 for _ in changes)
    if text_files:raise ValueError('存在未匹配的归档 TXT。')
    return fixed


def repair_one(path,api):
    naming,integrity,batch=api['naming'],api['integrity'],api['batch_archive']
    path=integrity.archive_path(path,api)
    api['check_destination'](path.parent)
    _,_,parts=integrity.documents(path,api)
    api['guard'](path.parent)
    with tempfile.TemporaryDirectory(prefix='.wx-quotes-',dir=str(path.parent)) as td:
        out=Path(td)/'archive'
        pending=[]
        fixed=0
        for src,dest,doc,meta in batch.destinations(path,out,parts):
            api['control'].check()
            fixed+=_repair_text(src,dest,doc,meta,api)
            pending.append((src,dest,doc,meta))
        if not fixed:return None,0
        # If only one chat changed, the other folders must still be present
        # in the independent copy. Never clone media on a no-op repair.
        first=batch.first_output(path,out,parts)
        for src,dest,doc,meta in pending:
            layout=naming.layout_for(src)
            doc['quotesVersion']=1
            copy_assets(src,dest,layout,api)
            batch.publish(dest,doc,meta,api,first)
        if naming.layout_for(path).batch:batch.finish(out,parts,api)
        api['control'].check()
        return _dest(path,out,naming),fixed

def run(folders,api):
    if not folders:raise api['Problem']('请选择本工具之前导出的网页归档。')
    outputs=[]
    fixed=skipped=0
    failures=[]
    paths=list(dict.fromkeys(folders))
    for i,path in enumerate(paths,1):
        api['control'].check()
        api['log'](f'正在核对第 {i}/{len(paths)} 份归档的引用和媒体…')
        try:
            dest,changed=repair_one(path,api)
            if dest:
                api['control'].record_copy(dest)
                outputs.append(str(dest))
                fixed+=changed
            else:skipped+=1
        except (api['Problem'],api['integrity'].CheckFailed) as exc:
            failures.append((i,str(exc)))
        except OSError:
            failures.append((i,'请确认文件可读取，且能在原归档旁保存副本。'))
        except (ValueError,RecursionError,KeyError,TypeError,IndexError,OverflowError):
            failures.append((i,'请检查归档完整性，并确认 TXT 与网页来自同一次导出。'))
    details=api['integrity'].batch_problems(failures)
    if not outputs and failures and not skipped:
        raise api['Problem']((failures[0][1] if len(paths)==1 else details)+'\n未生成副本。原件未改动。')
    if outputs:
        message=f'已修复 {fixed:,} 条引用，在原文件夹旁生成 {len(outputs)} 份「引用已修复」副本。原件未改动。'
        if skipped:message+=f'另有 {skipped} 份无需修复。'
    else:
        message=f'{skipped} 份归档没有需要修复的引用。未生成新副本，原件未改动。'
    if failures:message+='\n'+details
    return dict(message=message,outputs=outputs,fixed=fixed,skipped=skipped,errors=len(failures))
