"""Readable WeChat references. Treat messages as data, never as templates."""
import html
import re
import xml.etree.ElementTree as ET

SEP = '\n引用内容：'
MAX_XML = 2 * 1024 * 1024
FALLBACK = '[引用消息]'
LABELS = {'3':'图片','34':'语音','42':'名片','43':'视频','47':'表情','48':'位置',
          '50':'通话','62':'视频','10000':'系统消息','10002':'系统消息'}
MEDIA = {'img':'图片','videomsg':'视频','video':'视频','voicemsg':'语音','voice':'语音',
         'emoji':'表情','location':'位置','voipmsg':'通话','sysmsg':'系统消息',
         'card':'名片','recordinfo':'聊天记录','gameext':'表情'}
APP = {'1':'文字','2':'图片','3':'音乐','4':'视频','5':'链接','6':'文件','8':'表情',
       '19':'聊天记录','24':'笔记','33':'小程序','36':'小程序','51':'视频号','57':'引用',
       '63':'视频号','2000':'转账','2001':'红包'}
KNOWN = re.compile(r'<(?:\?xml\b|!DOCTYPE\b|!ENTITY\b|(?:msg|appmsg|img|videomsg|voicemsg|emoji|location|sysmsg|voipmsg|recordinfo|refermsg|gameext|card)(?=[\s>/]))',re.I)
UNSAFE = re.compile(r'<!\s*(?:DOCTYPE|ENTITY)\b',re.I)
PREFIX = re.compile(r'^(?:[A-Za-z0-9_.@-]{2,128})(?::|\*#\*)\r?\n')
TECH = re.compile(r'<(?:cdnthumbaeskey|aeskey|cdnthumburl|fromusername|appattach|secHashInfoBase64|md5|platform_signature)\b|\b(?:aeskey|cdnthumbaeskey|cdnmidimgurl|cdnthumburl)\s*=',re.I)
_OPEN = re.compile(r'<(img|videomsg|voicemsg|emoji|location|appmsg|voipmsg|sysmsg|recordinfo|gameext)\b',re.I)

def _plain(s):
    return s.strip(' \r\n\t\ufeff\x00')

def _unwrap(s):
    for _ in range(4):
        if s.startswith('<![CDATA[') and s.endswith(']]>'):
            s=_plain(s[9:-3])
        elif re.match(r'^&(?:amp;|lt;|#0*60;|#x0*3c;)',s,re.I):
            other=html.unescape(s)
            if other==s:break
            s=_plain(other)
        else:break
    return s

def _xml(s):
    if not s or len(s)>MAX_XML or UNSAFE.search(s) or '\x00' in s:return None
    try:
        return ET.fromstring(re.sub(r'^<\?xml\s+[^?]*\?>\s*','',s,count=1,flags=re.I))
    except (ET.ParseError,ValueError,LookupError,RecursionError,OverflowError):
        return None

def _tag(node):
    return node.tag.rsplit('}',1)[-1].lower()

def _child(node,name):
    if node is not None:
        return next((x for x in node if _tag(x)==name),None)

def _value(node,name):
    child=_child(node,name)
    if child is None:return ''
    return _plain(child.text or '')

def _safe(s):
    if not s:return ''
    check=_unwrap(_plain(s))
    if KNOWN.match(check) or TECH.search(check) or UNSAFE.search(check):return ''
    return s

def system_text(raw):
    """Only system rows use this filter. User-authored code must pass through verbatim."""
    fallback = '[系统通知]'
    if not raw or len(raw) > MAX_XML:
        return fallback

    def readable(value):
        # A text field can itself contain escaped XML, a CDATA payload or a fragment.
        for _ in range(4):
            if not value or '<' in value or TECH.search(value):
                return ''
            decoded = html.unescape(value)
            if decoded == value:
                return value
            value = decoded
        return ''

    body = _unwrap(_plain(raw))
    if '<' not in body:
        return readable(body) or fallback
    tree = _xml(body)
    if tree is not None:
        for tag in ('replacemsg', 'plain'):
            for node in tree.iter():
                if _tag(node) == tag and not len(node):
                    text = readable(_plain(node.text or ''))
                    if text:
                        return text
    return fallback

def _field(s,key):
    # Restricted recovery for malformed wrappers in earlier exports. No XML entities.
    start=re.search(r'<'+key+r'\b[^>]*>',s,re.I)
    if not start or start[0].endswith('/>'):return ''
    end=re.search(r'</'+key+r'\s*>',s[start.end():],re.I)
    if not end:return ''
    v=_plain(s[start.end():start.end()+end.start()])
    if v.startswith('<![CDATA[') and v.endswith(']]>'):return v[9:-3]
    return html.unescape(v)

def _app_summary(app,depth):
    t=_value(app,'type')
    title=_safe(_value(app,'title'))
    if t=='57':
        if not title:title=FALLBACK
        sub=_reference(app,depth+1)
        return title+(' ↳ '+sub if sub and sub!=FALLBACK else '')
    label='['+APP.get(t,'分享')+']'
    if t in ('2','8'):return label
    return label+(' '+title if title and title!=label else '')

def _summarize_node(node,depth):
    if depth>4:return FALLBACK
    tag=_tag(node)
    if tag=='appmsg':return _app_summary(node,depth)
    if tag in MEDIA:return '['+MEDIA[tag]+']'
    if tag in ('msg','refermsg','content'):
        for x in node:
            if _tag(x) in MEDIA or _tag(x) in ('appmsg','msg'):
                return _summarize_node(x,depth+1 if _tag(x)=='msg' else depth)
        if 'username' in node.attrib or 'nickname' in node.attrib:return '[名片]'
        for name in ('plain','replacemsg','content'):
            value=_value(node,name)
            if value:return summarize(value,depth=depth+1)
    return FALLBACK

def summarize(content,kind='',depth=0):
    """Preserve quoted ordinary text and collapse only WeChat payloads."""
    if depth>4:return FALLBACK
    known='['+LABELS[kind]+']' if kind in LABELS else ''
    if not content:return known or FALLBACK
    s=_plain(content)
    if len(s)>MAX_XML:return known or FALLBACK
    body=_unwrap(s)
    prefix=PREFIX.match(body)
    if prefix:
        remainder=_unwrap(_plain(body[prefix.end():]))
        if KNOWN.match(remainder) or TECH.search(remainder):body=remainder
    if not KNOWN.match(body):
        if TECH.search(body) or UNSAFE.search(body):return known or FALLBACK
        if known:return known
        return s or FALLBACK
    if UNSAFE.search(body):return known or FALLBACK
    if known:return known
    tree=_xml(body)
    if tree is not None:return _summarize_node(tree,depth)
    # Unescaped ampersands and truncated tags are common in old plain-text exports.
    first=_OPEN.search(body)
    if first:
        tag=first[1].lower()
        if tag in MEDIA:return '['+MEDIA[tag]+']'
        if tag=='appmsg':
            title=_safe(_field(body,'title'))
            t=_field(body,'type')
            if t=='57':return title or FALLBACK
            return '['+APP.get(t,'分享')+']'+(' '+title if title else '')
    return FALLBACK

def _reference(app,depth):
    ref=_child(app,'refermsg')
    if ref is None:return ''
    node=_child(ref,'content')
    if node is not None:
        for x in node:
            if _tag(x) in MEDIA or _tag(x) in ('msg','appmsg','refermsg'):
                return _summarize_node(x,depth)
    return summarize(_value(ref,'content'),_value(ref,'type'),depth)

def render_reply(raw):
    """Read direct fields so nested type, title and URL never shadow the outer reply."""
    if '<refermsg' not in raw.lower() and '57</type' not in raw:return None
    tree=_xml(_plain(raw))
    if tree is not None:
        app=tree if _tag(tree)=='appmsg' else _child(tree,'appmsg')
        if app is None:return None
        if _value(app,'type')!='57' and _child(app,'refermsg') is None:return None
        reply=_safe(_value(app,'title')) or _safe(_value(app,'des'))
        quoted=_reference(app,0)
    else:
        if len(raw)>MAX_XML or UNSAFE.search(raw):return '[引用] '+FALLBACK
        outer,sep,rest=raw.partition('<refermsg')
        if not sep and _field(outer,'type')!='57':return None
        reply=_safe(_field(outer,'title')) or _safe(_field(outer,'des'))
        quoted=summarize(_field(rest,'content'),_field(rest,'type')) if sep else ''
    return '[引用] '+(reply or FALLBACK)+(SEP+quoted if quoted else '')

def repair(text,kind):
    """Only generated non-text reply rows are eligible. Never rewrite typed messages."""
    if kind!='other' or not text.startswith(('[引用] ','[分享] ')) or SEP not in text:return text
    left,_,ref=text.partition(SEP)
    pretty=summarize(ref)
    if pretty==ref:return text
    return '[引用] '+left[5:]+SEP+pretty

def structured(text,kind):
    if kind=='other' and text.startswith('[引用] ') and SEP in text:
        before,_,ref=text.partition(SEP)
        if ref:return {'reply':before[5:],'text':ref}
