"""Apply local visual assets to new copies of complete v2 archives."""
import contextlib
import itertools
from pathlib import Path
import re
import sqlite3
import tempfile


def legacy_match(api, expected, book, m, msg, typ, des, sender, issue, visual):
    """Old HTML has no source fingerprint. A display name alone cannot identify a member."""
    _,label,text,_=api['rendered_message'](msg,typ,des,sender,expected,book,issue)
    if issue or m['who']!=label:
        raise ValueError('发言人不符或正文无法核对。')
    candidates={text}
    if m['k']=='file':
        title=api['leaf'](api['read_part'](msg,'title') or '附件')
        ext=api['read_part'](msg,'fileext').lower().strip(' .')
        candidates.update((title, title+'.'+(ext if ext in api['FILE_TYPES'] else 'bin')))
    elif m['k']=='video':
        candidates.add('[视频]')
    if m['text'] not in candidates:
        raise ValueError('消息内容不符。')
    if visual.stickers and typ&65535==47:
        # A placeholder carries no original sticker digest in older archives.
        return False
    if visual.avatars and expected['kind']=='group' and not m['me'] and m['k']!='system':
        # "who" is a display label. One member's nickname can match another
        # member's account ID, so it cannot identify the sender.
        return False
    return True


def destination(src,stage,naming):
    label=re.sub(r' · (?:引用已修复|本地增强版)(?:（\d+）)?$','',src.name)
    for i in itertools.count(1):
        end=' · 本地增强版'+('' if i==1 else f'（{i}）')
        candidate=src.with_name(naming._fit(label,220-len(end.encode()))+end)
        try:
            naming._rename_exclusive(stage,candidate)
            return candidate
        except FileExistsError:continue


def selected_messages(sources,media_filter,api):
    """Repeat the exporter's selection before comparing any message or digest."""
    stickers=bool(media_filter and 'sticker' in media_filter)
    for row in api['ordered_messages'](sources):
        body,typ=row[2:4]
        if media_filter and api['MEDIA_CODES'].get(typ&65535) not in media_filter:continue
        msg,issue,_=api['decode_body'](body)
        kind=api['export_kind'](typ,msg,stickers)
        if media_filter is None or kind in media_filter:
            yield row,msg,issue,kind


def _enhance_to(path,out,index,summary,rows,library,visual,api,first):
    repair=api['sibling']('repair_archive')
    naming=api['naming']
    layout=naming.layout_for(path)
    visual.layout=layout
    visual.begin_folder()
    integrity=api['integrity']
    media_filter=index.get('mediaFilter')
    for chat in index['chats']:
        expected=rows.get(chat['id'])
        if not expected or any(chat.get(k)!=expected[k] for k in ('kind','user')):
            raise integrity.CheckFailed('没有找到相同的会话。请选择导出时使用的那份备份。')
        if media_filter is None and chat['count']!=expected['count']:
            raise integrity.CheckFailed('会话消息数量不一致。请核对备份日期。若旧归档只选了部分消息类型，请从原备份重新导出并勾选头像或表情包。')
    uncertain=0
    (out/layout.data).mkdir(mode=0o700,parents=True)
    repair.copy_assets(path,out,layout,api)
    for text in integrity.txt_files(path):
        api['save_copy'](text,out/text.name)
    for chat in index['chats']:
        sid=chat['id']
        expected=rows[sid]
        digest=None
        if 'sourceSalt' in index:
            digest=integrity.SourceDigest(index['sourceSalt'],sid)
        book=library[sid][0][3]
        dest=out/layout.data/sid
        dest.mkdir(mode=0o700)
        it=selected_messages(library[sid],media_filter,api)
        seen=0
        for i in range(chat['chunks']):
            arr=integrity.read_chunk(path,chat,i,naming,media_filter)
            for m in arr:
                entry=next(it,None)
                if entry is None:raise ValueError('消息缺失。')
                row,msg,issue,kind=entry
                stamp,_,_,typ,des,sender=row
                me=api['message_direction'](des,sender)==0 and kind!='system'
                same_kind=m.get('k')==kind or (typ&65535==47 and m.get('k')=='sticker')
                if stamp!=m.get('t') or me!=m.get('me') or not same_kind:raise ValueError('消息顺序不符。')
                if digest:
                    digest.add(*row)
                elif not legacy_match(api,expected,book,m,msg,typ,des,sender,issue,visual):
                    uncertain+=1
                    seen+=1
                    continue
                visual.message(out,expected,m,msg,typ)
                seen+=1
            api['emit_chunk'](dest,sid,i,arr)
        if seen!=chat['count'] or next(it,None) is not None:raise ValueError('条数不符。')
        if digest and digest.value()!=chat['sourceDigest']:
            raise ValueError('来源消息不一致。')
        visual.chat(out,chat)
    api['batch_archive'].publish(out,index,summary,api,first)
    return uncertain


def enhance(path,parts,rows,library,visual,api,snapshot):
    snapshot.validate()
    api['guard'](path.parent)
    visual.note_reset()
    naming,batch=api['naming'],api['batch_archive']
    uncertain=0
    with tempfile.TemporaryDirectory(prefix='.wx-local-',dir=str(path.parent)) as td:
        out=Path(td)/'archive'
        first=batch.first_output(path,out,parts)
        for src,dest,index,summary in batch.destinations(path,out,parts):
            api['control'].check()
            uncertain+=_enhance_to(src,dest,index,summary,rows,library,visual,api,first)
        if naming.layout_for(path).batch:batch.finish(out,parts,api)
        snapshot.validate()
        api['control'].check()
        return destination(path,out,naming),uncertain


def run(args,api):
    problem=api['Problem']
    integrity=api['integrity']
    if not args.folder:raise problem('请选择完整的旧版网页归档。')
    if not args.avatars and not args.stickers:raise problem('请指定 --avatars 或 --stickers。')
    root,raw=api['locate'](args.source)
    source=Path(args.source).expanduser().resolve()
    expected_source=args.source_token
    # Share the expensive source scan only between archives that use the
    # same accounts. An unrelated account's missing DB must not taint others.
    paths=set()
    groups={}
    failures=[]
    completed={}
    uncertain=0
    for i,folder in enumerate(args.folder,1):
        api['control'].check()
        try:
            p=integrity.archive_path(folder,api)
            if p in paths:continue
            paths.add(p)
            if any(p==a or a in p.parents or p in a.parents for a in (source,root)):
                raise problem('备份与归档必须放在不同目录。')
            api['check_destination'](p.parent,source,root)
            api['log'](f'正在校验第 {i}/{len(args.folder)} 份归档…')
            index,_,parts=integrity.documents(p,api)
            tags=frozenset(c['id'].split('.')[0] for c in index['chats'])
            groups.setdefault(tags,[]).append((i,p,index,parts))
        except (problem,integrity.CheckFailed) as exc:
            failures.append((i,str(exc)))
        except (OSError,ValueError,RecursionError,KeyError,TypeError,OverflowError):
            failures.append((i,'请检查原归档能否通过校验，并确保可以读取整个文件夹。'))
    for tags,batch in groups.items():
        ids={chat['id'] for _,_,index,_ in batch for chat in index['chats']}
        with contextlib.ExitStack() as stack:
            try:
                accounts={}
                snapshot=api['SourceSnapshot'](root,raw,expected_source)
                rows,library,manifest,issues=api['index_files'](root,raw,stack,[],ids,accounts,snapshot)
                expected_source=snapshot.token
                if any(issues.values()):
                    raise problem(integrity.source_warning(issues)+'请核对导出时使用的备份。')
                lookup={r['id']:r for r in rows}
                if {sid.split('.')[0] for sid in lookup}!=tags:
                    raise problem('没有找到归档对应的微信账号。请选择导出时使用的备份。')
                visual=api['sibling']('local_assets').LocalAssets(api,root,raw,manifest,source,accounts,
                                                                  tags,args.avatars,args.stickers)
            except problem as exc:
                failures.extend((i,str(exc)) for i,*_ in batch)
                continue
            except (OSError,sqlite3.Error):
                failures.extend((i,'无法完整读取本机备份，请检查磁盘和读取权限。') for i,*_ in batch)
                continue
            for i,path,_,parts in batch:
                api['control'].check()
                api['log'](f'正在核对第 {i}/{len(args.folder)} 份归档的消息并生成副本…')
                try:
                    dest,skipped=enhance(path,parts,lookup,library,visual,api,snapshot)
                except (problem,integrity.CheckFailed) as exc:
                    failures.append((i,str(exc)))
                    continue
                except OSError:
                    failures.append((i,'请确认文件可读取，且能在原归档旁保存副本。'))
                    continue
                except (ValueError,RecursionError,KeyError,TypeError,IndexError,OverflowError,sqlite3.Error):
                    failures.append((i,'无法核对消息或发言人。请检查归档是否完整，并选择导出时的同一份备份。'))
                    continue
                api['control'].record_copy(dest)
                uncertain+=skipped
                completed[i]=(str(dest),dict(avatars=len(visual.portraits),chatAvatars=visual.contacts,
                              chats=visual.sessions,groupAvatars=len(visual.members),
                              stickers=visual.matched,stickerMessages=visual.total))
    if not completed:
        reason=failures[0][1] if len(args.folder)==1 else integrity.batch_problems(failures)
        raise problem(reason+'\n未生成副本。原件未改动。')
    outputs=[completed[i][0] for i in sorted(completed)]
    stats=[completed[i][1] for i in sorted(completed)]
    def total(key):return sum(r[key] for r in stats)
    message=f'已在原归档旁生成 {len(outputs)} 份「本地增强版」。原件未改动。'
    if not total('avatars') and not total('stickers'):
        message+='\n这次没有匹配到可以补充的图片。副本保留了原有内容。'
    else:
        if args.avatars:
            message+=f'\n{total("chats"):,} 个聊天中有 {total("chatAvatars"):,} 个匹配到头像。'
            if total('groupAvatars'):message+=f'另匹配到 {total("groupAvatars"):,} 张群成员头像。'
        if args.stickers and total('stickerMessages'):
            message+=f'\n{total("stickerMessages"):,} 条表情包中有 {total("stickers"):,} 条匹配到原图。'
    if uncertain:message+=f'\n旧网页中有 {uncertain:,} 条消息只保留了群成员显示名或表情占位，无法确认对应图片，已跳过补图。'
    if failures:message+='\n'+integrity.batch_problems(failures)
    return dict(message=message,outputs=outputs,stats=stats,errors=len(failures),uncertain=uncertain)
