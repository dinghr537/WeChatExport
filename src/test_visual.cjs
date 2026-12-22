'use strict';
// Exercises the real viewer functions on synthetic nodes, without loading any chat data or a browser.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const source=fs.readFileSync(path.join(__dirname,'index.html'),'utf8');
assert(source.includes('<title>微信聊天导出 · 离线阅读</title>'));
assert(source.includes('<meta name="generator" content="WeChatExport">'));
assert(source.includes('「微信聊天导出」的「帮助」菜单'));
const script=source.split('<script>')[1].split('</script>')[0];
const hash=crypto.createHash('sha256').update(script).digest('base64');
const csp=source.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/)[1];
assert(csp.includes("script-src file: 'sha256-"+hash+"'"));
for(const rule of ["default-src 'none'","img-src file:","media-src file:","connect-src 'none'","object-src 'none'","base-uri 'none'","form-action 'none'","frame-src 'none'","worker-src 'none'"])assert(csp.includes(rule));
assert.doesNotMatch(csp,/unsafe-eval|https?:|'self'|data:|blob:/i);
assert.doesNotMatch(script,/\b(fetch|WebSocket|XMLHttpRequest|sendBeacon|EventSource|innerHTML|outerHTML|insertAdjacentHTML|window\.open)\b/);
for(const attr of source.matchAll(/\b(?:href|src)="([^"]+)"/g))assert.match(attr[1],/^(?:#i-[a-z]+|data\/index\.js)$/);
const ids=Array.from(source.matchAll(/\sid="([^"]+)"/g),m=>m[1]);
assert.equal(new Set(ids).size,ids.length,'控件 ID 必须唯一');
for(const [,id] of source.matchAll(/\b(?:for|aria-labelledby|aria-controls|href)="#?([^"]+)"/g))assert(ids.includes(id),'引用了缺失控件 '+id);
for(const [,id] of script.matchAll(/\$\('([A-Za-z]+)'\)/g))assert(ids.includes(id),'脚本找不到控件 '+id);
new Function(script);
class E{
 constructor(tag){
  this.tag=tag;this.className='';this.childNodes=[];this.dataset={};this.style={setProperty(){}};this.value='';
  this.scrollTop=0;this.scrollHeight=800;this.clientHeight=480;
  this.classList={add:x=>{if(!this.classList.contains(x))this.className+=' '+x},
   remove:x=>{this.className=this.className.split(' ').filter(y=>y!==x).join(' ')},
   contains:x=>this.className.split(' ').includes(x),
   toggle:(x,b)=>this.classList[(b??!this.classList.contains(x))?'add':'remove'](x)}
 }
 append(...nodes){for(const n of nodes){if(n instanceof E)n.parent=this;this.childNodes.push(n)}}
 prepend(...nodes){const old=this.childNodes;this.childNodes=[];this.append(...nodes,...old)}
 replaceChildren(...nodes){this.childNodes=[];this.append(...nodes)}
 remove(){this.replaceWith()}
 replaceWith(...nodes){
  if(this.parent)this.parent.childNodes.splice(this.parent.childNodes.indexOf(this),1,...nodes);
 }
 set textContent(v){this.childNodes=[v]}
 get textContent(){return this.childNodes.map(n=>n instanceof E?n.textContent:n).join('')}
 setAttribute(k,v){this[k]=v}
 removeAttribute(k){delete this[k]}
 hasAttribute(k){return this[k]!==undefined}
 get children(){return this.childNodes.filter(n=>n instanceof E)}
 get firstElementChild(){return this.children[0]}
 get options(){return this.children}
 add(opt){this.append(opt)}
 querySelectorAll(q){return this.all(q).filter(n=>n!==this)}
 querySelector(q){return this.querySelectorAll(q)[0]||null}
 contains(node){return node===this||this.children.some(n=>n.contains(node))}
 getBoundingClientRect(){return {top:0,bottom:this.clientHeight,height:this.clientHeight}}
 click(){if(!this.disabled)return this.onclick?.({target:this})}
 focus(){this.focused=true}
 select(){}
 showModal(){this.open=true}
 close(){this.open=false;this.onclose?.()}
 all(selector){
  const matches=selector[0]==='.'?this.className.split(' ').includes(selector.slice(1)):this.tag===selector;
  return [...(matches?[this]:[]),...this.childNodes.flatMap(n=>n instanceof E?n.all(selector):[])]
 }
}
const elements=new Map(),doc={addEventListener(){},createElement:t=>new E(t),createElementNS:(_,t)=>new E(t),getElementById(id){if(!elements.has(id))elements.set(id,new E(id));return elements.get(id)}};
const win={addEventListener(){}},loc={protocol:'file:'};
const harness='window.test={avatar,portrait,highlight,local,link,searchBody,faceNames,sticker,'+
 'preview(c){list=[c];listAt=0;moreChats()},'+
 'record(chat,m,q){current=chat;anchor="1-2";searchTerm=q;const p={c:1,i:2,m};record(p);return p.node},'+
 'hits(chat,m){const job={q:"捂脸",visible:0,hits:[{chat,me:m.me,who:m.who,excerpt:m.text,avatar:portrait(m,chat)}]};run=job;hits(job,true)}};return;';
new Function('document','window','location',script.replace('\nfilterList();','\n'+harness))(doc,win,loc);
const api=win.test,el=id=>doc.getElementById(id);
const av='media/avatars/'+'a'.repeat(32)+'.jpg',own=av.replace('aaaa','bbbb'),specific=av.replace('aaaa','dddd');
const gif='media/stickers/'+'b'.repeat(32)+'.gif';
const person={name:'示例',kind:'person',avatar:av,selfAvatar:own,preview:'早上好[捂脸]'},group={...person,kind:'group'};
const msg={k:'text',text:'头[捂脸][旺柴][呲牙]尾[捂臉][Facepalm][未知]',who:'小周',me:false};
assert.equal(api.portrait(msg,person),av);
assert.equal(api.portrait(msg,group),'');
assert.equal(api.portrait({...msg,me:true},group),own);
assert.equal(api.portrait({...msg,me:true,avatar:specific},group),specific);
assert.equal(api.portrait({...msg,avatar:specific},group),specific);
api.preview(group);
assert.equal(el('chats').all('img')[0].src,av);
assert.equal(el('chats').all('.face')[0].title,'[捂脸]');
const bubble=api.record(person,msg,'捂脸');
assert.equal(bubble.all('img')[0].src,av);
assert.equal(bubble.all('.words')[0].textContent,msg.text);
assert.deepEqual(bubble.all('.face').map(n=>n.dataset.glyph),['🤦','🐶','😁','🤦','🤦']);
assert.equal(bubble.all('mark')[0].textContent,'[捂脸]');
assert.equal(api.record(group,msg).all('img').length,0);
assert.equal(api.record(group,{...msg,me:true}).all('img')[0].src,own);
api.hits(group,{...msg,avatar:specific});
assert.equal(el('results').all('img')[0].src,specific);
assert.equal(el('results').all('.face').length,5);
for(const kind of [true,false]){
 const face=api.avatar('示例',kind,false,av);
 const image=face.all('img')[0];image.onload();assert(image.className.includes('ready'));
 image.onerror();assert.equal(face.all('img').length,0);assert(kind?face.all('i').length===4:face.textContent==='示')
}
const quote={reply:'回复[笑脸]',text:'引用[旺柴]'};
const reply={k:'other',text:'[引用] 回复[笑脸]\n引用内容：引用[旺柴]',quote};
const response=api.record(person,reply,'旺柴');
assert.equal(response.all('.face').length,2);
assert.equal(response.all('blockquote')[0].textContent,quote.text);
assert.equal(api.searchBody(reply),reply.text);
const literal='\x60[捂脸]\x60 \x60\x60\x60\n[旺柴]\n\x60\x60\x60 [未知] [OK](https://example.invalid) <img src=x> [constructor]';
const code=api.record(group,{...msg,text:literal},'旺柴');
assert.equal(code.all('.face').length,0);assert.equal(code.all('img').length,0);assert.equal(code.all('a').length,0);assert.equal(code.all('.words')[0].textContent,literal);
for(const q of ['','头[捂脸][旺','柴][呲牙]尾','[','尾[','捂','牙','脸][旺柴][呲牙]尾[捂','facepalm','🟢'])assert.equal(api.record(person,msg,q).all('.words')[0].textContent,msg.text);
for(const suffix of ['gif','webp','jpg','png']){
 const file=gif.replace('.gif','.'+suffix);
 const card=api.record(group,{k:'sticker',src:file,text:'[表情] 好耶'});
 assert(!card.all('.bubble').length);
 const button=card.all('.sticker')[0],image=button.all('img')[0];
 assert.equal(image.src,file);button.onclick();assert.equal(el('large').src,file);
 assert.equal(el('tools').all('a')[0].href,file);image.onerror();assert.equal(card.all('.unavailable').length,1)
}
assert.match(api.sticker({k:'sticker',missing:'没有本地原件'}).textContent,/没有本地原件/);
for(const bad of ['https://example.invalid/p.gif','file:///private/confidential','//example.invalid/z.jpg','data:image/jpeg;base64,123','../outside','media/../x.jpg','media/%2e%2e/x.jpg','media/abc\\x.jpg','media/x.jpg?x','media/x.jpg\n','media/a//b.gif','media/x.jpg#xy','media/.x.jpg','javascript:alert(1)']){
 assert.equal(api.local(bad),'');assert.equal(api.link(bad,'',''),null);
 assert(!api.avatar('甲',false,false,bad).all('img').length);
 assert(!api.sticker({k:'sticker',src:bad}).all('img').length)
}
for(const path of [gif.replace('.gif','.svg'),gif.toUpperCase(),av,'media/stickers/123.gif'])assert.equal(api.sticker({k:'sticker',src:path}).all('img').length,0);
for(const url of ['http:','https:','blob:','data:']){loc.protocol=url;assert.equal(api.local(av),'');assert.equal(api.link(gif,'',''),null)}
loc.protocol='file:';
console.log('PASS 头像、贴纸和表情显示，'+api.faceNames.size+' 个表情名称，引用、搜索、原文复制和离线边界。');

// Exercise navigation with the reader's actual event handlers, script callback
// and cache. Fake "script loads" serve only synthetic rows in memory.
const base=1700000000, sid=i=>String(i).padStart(12,'0')+'.'+'a'.repeat(32);
const chat=(i,n)=>({id:sid(i),name:'同名示例',user:'示例'+i,account:'本机账号'+i,kind:'person',
 count:n,chunks:Math.ceil(n/600),latest:base+n-1,preview:'示例消息'});
const rows=(n,offset=0)=>Array.from({length:n},(_,i)=>({t:base+offset+i,k:'text',who:'示例',me:false,text:'消息 '+(offset+i)}));
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
async function ready(test){
 for(let i=0;i<30&&!test();i++)await tick();
 assert.ok(test(),'异步界面未就绪');
}
function ui(chats,load,options={}){
 const elements=new Map(),events={},win={WXIndex:{version:2,integrityVersion:1,chats,...options.index},
   navigator:options.navigator,localStorage:options.storage,
    addEventListener:(event,fn)=>{events[event]=fn}};
 const get=id=>{if(!elements.has(id))elements.set(id,new E(id));return elements.get(id)};
 for(const [tag,id] of source.matchAll(/<[a-z][^>]*\bid="([^"]+)"[^>]*>/gi)){
   const node=get(id);node.id=id;node.hidden=/\shidden\b/.test(tag);
 }
 const doc={documentElement:{},getElementById:get,createElement:t=>new E(t),createElementNS:(_,t)=>new E(t),addEventListener:win.addEventListener,
   head:{append(s){
    const layout=options.index?.layout;
    const pattern=layout==='batch'?/^[^/]+\/归档资料（请保留）\/([\w.-]+)\/(\d+)\.js$/:
     layout==='single'?/^归档资料（请保留）\/([\w.-]+)\/(\d+)\.js$/:/^data\/([\w.-]+)\/(\d+)\.js$/;
    const [,id,index]=s.src.match(pattern)||[];
    assert(id,'只允许匹配本次导出形式的消息分块');
    if(layout==='batch')assert.equal(s.src.split('/')[0],chats.find(c=>c.id===id).folder);
    Promise.resolve().then(()=>load(id,+index)).then(data=>{
     if(!data){s.onerror();return}
     win.WXChunk(id,+index,data);s.onload()
    })
   }}};
 const inspect='\nwindow.api={show,scan,goPage,expand,readClock,setLanguage,tr,caption,get active(){return current},get job(){return run},get shown(){return shown}};\nfilterList();';
 const start=new Function('document','window','location','matchMedia','requestAnimationFrame','Option',
   script.replace('\nfilterList();',inspect));
 start(doc,win,{protocol:'file:'},()=>({matches:!!options.narrow}),fn=>queueMicrotask(fn),
   function Option(text,value){const opt=new E('option');opt.textContent=text;opt.value=value;return opt});
 return {get,api:win.api,doc,events}
}
const checks=[];
function check(label,fn){checks.push([label,fn])}

check('页面语言跟随系统，可单独切换，禁用偏好存储也能阅读',async()=>{
 const writes=new Map();
 const storage={getItem:k=>writes.get(k),setItem:(k,v)=>writes.set(k,v),removeItem:k=>writes.delete(k)};
 const sample={...chat(1,1),name:'搜索',preview:'[视频]',previewKind:'video'};
 const literal={...chat(2,1),name:'图片',preview:'[视频]'};
 const data=[{t:base,k:'text',text:'[视频] {1} 搜索',who:'系统',me:false}];
 const opts={navigator:{languages:['zh-HK']},storage};
 const {get,api,doc}=ui([sample,literal],()=>data,opts);
 await ready(()=>api.shown.length);
 assert.equal(doc.documentElement.lang,'zh-Hant');
 assert.match(doc.title,/微信聊天匯出/);
 assert.equal(get('title').textContent,'搜索');
 assert.equal(get('quickChips').children[2].textContent,'影片');
 api.setLanguage('en');
 assert.equal(doc.documentElement.lang,'en');
 assert.equal(get('title').textContent,'搜索');
 assert.equal(get('count').textContent,'1 message');
 assert.equal(get('quickChips').children[2].textContent,'Videos');
 assert.deepEqual(get('chats').all('.preview').map(n=>n.textContent),['[Video]','[视频]']);
 assert.equal(get('records').all('.words')[0].textContent,'[视频] {1} 搜索');
 assert.equal(api.caption('[图片]','file'),'[图片]');
 assert.equal(api.tr('{0} 条消息','{1}').startsWith('{1}'),true);
 get('here').click();get('query').value='搜索';await api.scan();
 const run=api.job;assert.equal(run.count,1);
 api.setLanguage('zh-Hans');
 assert.equal(api.job,run);assert.equal(get('query').value,'搜索');
 assert.equal(get('results').all('mark')[0].textContent,'搜索');
 assert.deepEqual([...writes],[['WeChatExport.readerLanguage','zh-Hans']]);
 assert.equal(ui([literal],()=>data,opts).doc.documentElement.lang,'zh-Hans');
 api.setLanguage('system');assert.equal(doc.documentElement.lang,'zh-Hant');assert.equal(writes.size,0);
 const blocked={getItem(){throw Error()},setItem(){throw Error()},removeItem(){throw Error()}};
 const safe=ui([literal],()=>data,{storage:blocked,navigator:{language:'en-US'}});
 await ready(()=>safe.api.shown.length);assert.equal(safe.doc.documentElement.lang,'en');
 safe.api.setLanguage('zh-Hans');assert.equal(safe.doc.documentElement.lang,'zh-Hans');
 safe.api.setLanguage('invalid');assert.equal(safe.doc.documentElement.lang,'zh-Hans');
 assert.equal(safe.get('title').textContent,'图片')
});
check('系统消息过滤和普通文字原样显示',()=>{
 const raw='<sysmsg><private>INTERNAL_ONLY</private></sysmsg>';
 const sys={...msg,k:'system',text:raw};
 assert.doesNotMatch(api.record(person,sys).textContent,/INTERNAL_ONLY/);
 assert.doesNotMatch(api.searchBody(sys),/INTERNAL_ONLY/);
 assert.equal(api.record(person,{...sys,k:'text'}).all('.words')[0].textContent,raw);
 const reply={...sys,k:'other',text:'[引用] 正文\n引用内容：<msg><img alt="INTERNAL_ONLY"/></msg>'};
 assert.doesNotMatch(api.record(person,reply).textContent,/INTERNAL_ONLY/);
 assert.doesNotMatch(api.searchBody(reply),/INTERNAL_ONLY/);
});
check('区分未勾选、封面和保存原件',()=>{
 const c=chat(1,1),path='media/'+c.id+'/1';
 const omit=api.record(c,{...msg,k:'audio',text:'[语音]',missing:'未勾选此类文件'});
 assert.match(omit.textContent,/语音/);assert.match(omit.textContent,/未勾选|未选择/);
 const poster=api.record(c,{...msg,k:'video',text:'[视频]',poster:path+'.jpg',missing:'备份中只找到视频封面'});
 assert.match(poster.all('.tag')[0].textContent,/封面/);
 const audio=api.record(c,{...msg,k:'audio',text:'[语音]',src:path+'.wav',raw:path+'.silk'});
 assert.deepEqual(audio.all('a').map(n=>n.href),[path+'.wav',path+'.silk']);
 const wrong=api.record(c,{...msg,k:'image',text:'[图片]',src:'media/'+sid(2)+'/1.jpg',raw:'media/'+sid(2)+'/2.bin'});
 assert.equal(wrong.all('img').length+wrong.all('a').length,0);
 assert.equal(api.searchBody({k:'file',name:'测试.txt',text:'测试.txt'}),'测试.txt');
 assert.doesNotMatch(api.link(path+'.bin','测试.dmg','保存').download,/\.dmg$/);
});
check('提示解码失败但不猜测用户文字',()=>{
 const issue='需要 Zstd 字典（编号 5）',text='[文字 · '+issue+']';
 const normal=api.record(person,{...msg,text});
 assert.equal(normal.all('.words')[0].textContent,text);
 const unreadable=api.record(person,{...msg,text,issue});
 assert.match(unreadable.textContent,/无法读取|未能读取/);
 unreadable.all('.issue')[0].click();assert.match(el('note').textContent,/重新导出/);
 assert.match(el('note').textContent,/帮助.*微信消息字典/);
 assert.doesNotMatch(el('note').textContent,/更多工具/);
});
check('同名会话、归档范围和隐私',async()=>{
 const {get,doc,api}=ui([chat(1,2),chat(2,2)],()=>rows(2),{index:{
  sourceIssues:{databases:1,tables:0,wal:0},missing:3,unreadable:1,mediaFilter:['image','sticker']}});
 await ready(()=>api.shown.length>0);
 assert(!doc.title?.includes('同名示例'));
 assert(get('chats').all('.conv').every((b,i)=>b.textContent.includes('本机账号'+(i+1))));
 assert.equal(get('coverage').hidden,false);
 get('coverage').click();
 const details=get('fields').textContent+get('note').textContent;
 for(const words of ['来源','图片','表情','正文','媒体'])assert(details.includes(words),words);
});
check('从会话筛选转搜消息、回到原文、退出释放结果',async()=>{
 const {get,api}=ui([chat(1,64)],()=>rows(64));
 await ready(()=>api.shown.length>0);
 get('filter').value='消息 37';get('filter').oninput();
 assert.equal(get('searchMessages').hidden,false);
 get('searchMessages').click();
 assert.equal(get('query').value,'消息 37');
 await ready(()=>api.job?.done);
 const result=get('results').all('.hit')[0];assert(result);result.click();
 await ready(()=>get('records').all('.focused').length===1);
 assert.equal(get('records').all('mark')[0].textContent,'消息 37');
 assert.equal(api.shown.find(p=>p.i===37).time.hidden,false);
 get('closeSearch').click();
 assert.equal(api.job,null);
 assert.equal(get('results').all('.hit').length,0);
 assert.equal(get('chats').all('.conv').length,1);
});
check('邻接文件缺失时保留已读消息并能重试',async()=>{
 const c=chat(1,601);let missing=0;
 const {get,api}=ui([c],(_,i)=>i===missing?null:rows(i?1:600,i*600));
 await ready(()=>api.shown.length||!get('state').hidden);
 assert.equal(api.shown.length,1);
 assert.match(get('earlier').textContent,/重试/);
 missing=-1;await api.expand(-1);assert.equal(api.shown.length,65);
 const next=ui([c],(_,i)=>i===1?null:rows(600));
 await next.api.show(c,{c:0,i:599,q:'消息'});
 assert(next.api.shown.some(p=>p.i===599));
 assert.match(next.get('later').textContent,/重试/);
});
check('分块数量不符与缺失文件不能伪装为零结果',async()=>{
 const {api,get}=ui([chat(1,601)],(_,i)=>i===0?rows(10):null);
 get('query').value='不存在';await api.scan();
 assert.equal(api.job.failed,2);
 assert.match(get('results').textContent,/导出的聊天在哪？.*检查复制后的文件/);
 assert.doesNotMatch(get('results').textContent,/更多工具|修复旧网页|给旧网页加上/);
});
check('窄屏未选择聊天前不会误搜第一人',async()=>{
 const {api,get}=ui([chat(1,2),chat(2,2)],()=>rows(2),{narrow:true});
 await tick();
 assert.equal(api.active,null);
 get('mobileSearch').click();
 assert(get('one').disabled);
});
check('按类型查找文件，无关键词也能跳转',async()=>{
 const {get,api}=ui([chat(1,2)],()=>[rows(1)[0],{...rows(1,1)[0],k:'file',text:'计划.pdf',name:'计划.pdf'}]);
 await ready(()=>api.shown.length>0);
 get('here').click();get('messageType').value='file';get('messageType').onchange();
 await ready(()=>api.job?.done);
 assert.equal(get('results').all('.hit').length,1);
 get('results').all('.hit')[0].click();
 await ready(()=>get('records').all('.focused').length===1);
});
check('大量命中仅保留当前页摘录，快速翻页不串页',async()=>{
 const {get,api}=ui([chat(1,12000)],(_,i)=>rows(600,i*600));
 get('query').value='消息';await api.scan();
 assert.equal(api.job.count,12000);
 assert(api.job.hits.length<=50);
 assert.equal(get('results').all('.hit').length,50);
 assert(get('results').all('.hit')[0].textContent.includes('消息 11999'));
 await api.goPage(1);
 assert(get('results').all('.hit')[0].textContent.includes('消息 11949'));
 await Promise.all([api.goPage(1),api.goPage(-1)]);
 assert(get('results').all('.hit')[0].textContent.includes('消息 11949'));
 await api.goPage(-1);
 assert.equal(get('results').all('.hit').length,50);
});
check('日期输入支持全角数字并拒绝无效时刻',async()=>{
 const {api}=ui([],()=>[]);
 const day=new Date(2025,0,2);
 assert.equal(api.readClock(day,'０９：３０')?.getHours(),9);
 assert.equal(api.readClock(day,'０９：３０')?.getMinutes(),30);
 assert.equal(api.readClock(day,'24:30'),null);
});
check('关闭无日期会话的日历后不继续扫描',async()=>{
 let resume;const reads=[];
 const {api,get}=ui([chat(1,1800)],async(_,block)=>{
  reads.push(block);
  if(block===0)await new Promise(resolve=>{resume=resolve});
  return rows(600).map(m=>({...m,t:0}))
 });
 await ready(()=>api.shown.length>0);
 const loading=get('jump').click();await ready(()=>resume);
 get('closeTime').click();resume();await loading;
 assert.deepEqual(reads,[2,0])
});
check('日历跨越没有消息的日期时说明实际落点',async()=>{
 const start=new Date(2025,3,1,12,30).getTime()/1000;
 const {api,get}=ui([chat(1,2)],()=>rows(2).map((m,i)=>({...m,t:start+i*2*86400})));
 await ready(()=>api.shown.length>0);
 await get('jump').click();
 await ready(()=>get('monthDays').children.some(n=>n.classList.contains('dot')));
 const day2=get('monthDays').children.find(n=>n.dataset.date==='2025-04-02');
 day2.click();
 assert.match(get('dayCount').textContent,/当天没有消息/);
 await get('goTime').click();
 const target=get('records').all('.located')[0];
 assert(target);
 assert.match(target.textContent,/当天没有消息.*2025-04-03/);
 assert.match(target.textContent,/消息 1/);
});
check('键盘查找会话时不误切到全文搜索',async()=>{
 const {api,get}=ui([chat(1,2),chat(2,2)],()=>rows(2));
 await ready(()=>api.shown.length>0);
 const filter=get('filter');filter.value='同名示例';filter.oninput();
 const [first]=get('chats').all('.conv');
 filter.onkeydown({key:'Enter',preventDefault(){}});
 assert.equal(get('finder').hidden,true);
 assert.equal(first.focused,true);
});
check('关闭搜索后，别的会话不沿用之前选的类型和词',async()=>{
 const {api,get}=ui([chat(1,2),chat(2,2)],()=>rows(2));
 await ready(()=>api.shown.length>0);
 get('here').click();get('query').value='上次查过的词';
 get('messageType').value='audio';get('messageType').onchange();
 await ready(()=>api.job?.done);
 get('closeSearch').click();
 await get('chats').all('.conv')[1].click();
 get('here').click();
 assert.equal(get('messageType').value,'');
 assert.equal(get('query').value,'');
 assert.equal(api.job,null)
});
check('停止后迟到的消息不能污染新一次搜索',async()=>{
 let resume;
 const {get,api}=ui([chat(1,12)],async()=>{
  await new Promise(resolve=>{resume=resolve});return rows(12)
 },{narrow:true});
 get('mobileSearch').click();
 get('query').value='消息';const old=api.scan();
 await ready(()=>resume);get('cancel').click();
 assert.equal(api.job.cancelled,true);
 assert.equal(get('retrySearch').hidden,false);
 get('query').value='消息 11';const current=api.scan();
 resume();
 await Promise.all([old,current]);
 assert.equal(api.job.count,1);
 assert.equal(get('results').all('.hit').length,1);
 assert.match(get('results').all('.hit')[0].textContent,/消息 11/)
});
check('跨会话翻页保留位置、顺序和已选项',async()=>{
 const list=Array.from({length:13},(_,i)=>chat(i+1,21));
 const {get,api}=ui(list,id=>rows(21,Number(id.slice(0,12))*100));
 get('query').value='消息';await api.scan();
 assert.equal(api.job.count,273);
 await api.goPage(1);
 const hit=get('results').all('.hit')[0];
 assert.match(hit.textContent,/消息 312/);
 hit.click();await ready(()=>get('records').all('.focused').length>0);
 await api.goPage(1);await api.goPage(-1);
 assert.equal(get('results').all('.hit')[0]['aria-current'],'true');
 assert.equal(api.active.id,list[2].id)
});
check('兼容旧索引且不显示重复会话或越界文件',async()=>{
 const a=chat(1,2),b=chat(2,2),bad={...b,id:'../escape'};
 const {get,api}=ui([null,null,a,a,b,bad],id=>{
  assert.equal(id,b.id);return rows(2)
 },{index:{integrityVersion:undefined}});
 await ready(()=>api.shown.length>0);
 assert.equal(get('chats').all('.conv').length,1);
 assert.equal(get('coverage').hidden,false);
 get('coverage').click();
 assert.match(get('fields').textContent,/聊天信息异常/);
 assert(!get('note').textContent.includes('文件校验通过'))
});
check('高频会话中显示时间间隔，避免几小时都没有时间',async()=>{
 const {api}=ui([chat(1,64)],()=>rows(64).map((m,i)=>({...m,t:base+i*60})));
 await ready(()=>api.shown.length>0);
 assert(api.shown.filter(p=>!p.time.hidden).length>=12)
});
check('输入半角编号可找到全角原文并保留原始字符',async()=>{
 const c={...chat(1,1),name:'测试ＡＢＣ'},text='编号 ＡＢＣ：２０２６。';
 const {api,get}=ui([c],()=>[{...rows(1)[0],text}]);
 get('filter').value='abc';get('filter').oninput();
 assert.equal(get('chats').all('.conv').length,1);
 get('query').value='abc:2026';await api.scan();
 assert.equal(api.job.count,1);
 get('results').all('.hit')[0].click();
 await ready(()=>get('records').all('.focused').length===1);
 assert.equal(get('records').all('.words')[0].textContent,text);
 assert.equal(get('records').all('mark')[0].textContent,'ＡＢＣ：２０２６')
});
check('未选表情时只搜索表情占位，不误认手打文字',async()=>{
 const body=rows(3).map((m,i)=>({...m,k:['text','other','sticker'][i],text:'[表情]'}));
 body[2].missing='未勾选此类文件';
 const {api,get}=ui([chat(1,3)],()=>body);
 get('messageType').value='sticker';await api.scan();
 assert.equal(api.job.count,2);
 assert.equal(get('records').all('.words').length,1);
 assert.match(get('records').textContent,/未勾选表情包/);
 assert.equal(get('records').all('img').length,0)
});
check('跨月键盘选择日期，越界时保持当前日期',async()=>{
 const dates=[new Date(2025,3,30,10),new Date(2025,4,1,12)];
 const {api,get}=ui([chat(1,2)],()=>rows(2).map((m,i)=>({...m,t:dates[i].getTime()/1000})));
 await ready(()=>api.shown.length>0);
 await get('jump').click();
 const chosen=()=>get('monthDays').children.find(n=>n['aria-pressed']==='true');
 const move=key=>chosen().onkeydown({key,preventDefault(){}});
 assert.equal(chosen().dataset.date,'2025-04-30');
 move('ArrowRight');assert.equal(chosen().dataset.date,'2025-05-01');
 move('ArrowRight');assert.equal(chosen().dataset.date,'2025-05-01');
 move('ArrowLeft');assert.equal(chosen().dataset.date,'2025-04-30')
});
check('小图可用按钮放大并在切换图片时恢复默认尺寸',()=>{
 const c=chat(1,1),m={...msg,k:'image',text:'[图片]',src:'media/'+c.id+'/1.jpg'};
 const photo=api.record(c,m).all('.media')[0];photo.click();
 const image=el('large'),zoom=el('tools').all('button')[0];
 image.clientWidth=image.naturalWidth=120;
 zoom.click();
 assert(el('lamp').classList.contains('zoom'));
 assert(parseInt(image.style.width,10)>120);
 assert.match(zoom.textContent,/还原/);
 el('light').close();photo.click();
 assert(!el('lamp').classList.contains('zoom'));
 assert.equal(image.style.width,'');
 el('light').close()
});
check('未收到播放事件时切换会话也会停止语音',async()=>{
 const c=chat(1,1),other=chat(2,1),ask=rows(1)[0];
 const {api,get}=ui([c,other],id=>id===c.id?[{...ask,k:'audio',text:'[语音]',src:'media/'+id+'/1.wav'}]:[ask]);
 await ready(()=>api.shown.length>0);
 const audio=get('records').all('audio')[0];
 let stopped=false;
 audio.paused=true;audio.play=async()=>{};audio.pause=()=>{stopped=true};
 get('records').all('.voice')[0].click();
 await api.show(other);
 assert(stopped)
});
check('再次点搜消息保留当前关键词和页码',async()=>{
 const {api,get}=ui([chat(1,61)],()=>rows(61));
 get('findBtn').click();get('query').value='消息';await api.scan();
 await api.goPage(1);
 const active=api.job;
 get('findBtn').click();
 assert.equal(get('query').value,'消息');
 assert.equal(api.job,active);
 assert.equal(get('page').textContent,'2 / 2')
});
check('引用、系统、文字和其他分享可以分开查找',async()=>{
 const messages=rows(4);
 Object.assign(messages[1],{k:'other',quote:{reply:'好',text:'收到'}});
 Object.assign(messages[2],{k:'system',text:'系统通知'});
 Object.assign(messages[3],{k:'other',text:'[分享] 新闻'});
 const {api,get}=ui([chat(1,4)],()=>messages);
 for(const [i,kind] of ['text','quote','system','other'].entries()){
  get('messageType').value=kind;await api.scan();
  assert.equal(api.job.count,1);
  assert.equal(api.job.hits[0].i,i)
 }
});
check('无法确认聊天类型时保留已有发言人，不显示错误头像',async()=>{
 const c={...chat(1,3),kind:'unknown',avatar:av};
 const messages=rows(3);
 messages[0].who='未识别群聊中的发言人';
 messages[1].who='方向未知';
 Object.assign(messages[2],{k:'system',who:'系统'});
 const {api,get}=ui([c],()=>messages);
 await ready(()=>api.shown.length>0);
 assert(get('records').all('.speaker').some(n=>n.textContent===messages[0].who));
 assert.equal(get('records').all('img').length,0);
 get('query').value='消息';await api.scan();
 assert(get('results').all('.snippet').some(n=>n.textContent.includes(messages[0].who)));
 assert.equal(get('results').all('img').length,0)
});
check('缺少时间时明确显示未知，不显示虚构日期',async()=>{
 const {api,get}=ui([chat(1,4)],()=>rows(4).map(m=>({...m,t:0})));
 await ready(()=>api.shown.length>0);
 const dates=get('records').all('.day').filter(n=>!n.hidden);
 assert.deepEqual(dates.map(n=>n.textContent),['时间未知']);
 await get('jump').click();
 assert(get('goTime').disabled);assert.match(get('rangeTime').textContent,/没有带时间/)
});
check('旧版分享式引用和带发言人前缀的元数据不进入正文、预览或搜索',async()=>{
 const payload='demo_member:\n&lt;msg&gt;&lt;img aeskey="MOCK_METADATA"/&gt;&lt;/msg&gt;';
 const text='[分享] 收到\n引用内容：'+payload;
 for(const quote of [undefined,{reply:'收到',text:payload}]){
  const m={...msg,k:'other',text,quote};
  assert.doesNotMatch(api.searchBody(m),/MOCK_METADATA/);
  assert.match(api.searchBody(m),/\[图片\]/);
  const display=api.record(person,m);
  assert.equal(display.all('blockquote')[0].textContent,'[图片]');
  assert.equal(api.record(person,{...m,k:'text'}).all('.words')[0].textContent,text)
 }
 const {get}=ui([{...chat(1,1),preview:text}],()=>rows(1),{narrow:true});
 assert.doesNotMatch(get('chats').textContent,/MOCK_METADATA/);
 assert.match(get('chats').textContent,/收到/)
});
check('归档说明能定位缺失媒体和未读取的正文，二者统计互不干扰',async()=>{
 const c=chat(1,11),path='media/'+c.id+'/',missing='备份中未找到可读取的文件',issue='需要 Zstd 字典（编号 5）';
 const data=[
  {k:'image',text:'[图片]',missing},
  {k:'video',text:'[视频]',poster:path+'poster.jpg',missing:'备份中只找到视频封面'},
  {k:'file',text:'报告.pdf',name:'报告.pdf',missing:'消息编号重复，无法确定对应文件'},
  {k:'audio',text:'[语音]',missing,issue},
  {k:'image',text:'[图片]',missing:'未勾选此类文件'},
  {k:'image',text:'[图片]',thumb:true,src:path+'small.jpg'},
  {k:'audio',text:'[语音]',raw:path+'raw.silk',playable:false,missing:'格式暂不支持，已保留原件'},
  {k:'sticker',text:'[表情]',missing:'备份中未找到表情原图'},
  {k:'text',text:'[文字 · '+issue+']'},
  {k:'text',text:'[文字 · '+issue+']',issue},
  {k:'file',text:'原件.pdf',name:'原件.pdf',src:path+'ok.pdf'}
 ].map((m,i)=>({...rows(1,i)[0],...m}));
 for(const narrow of [false,true]){
  const {api,get}=ui([c],()=>data,{narrow,index:{missing:4,unreadable:2}});
  get('coverage').click();
  const open=kind=>get('fields').all('button').find(b=>b.dataset.kind===kind);
  assert.match(open('missing').textContent,/查看.*4/);
  assert.match(open('unreadable').textContent,/查看.*2/);
  open('missing').click();await ready(()=>api.job?.done);
  assert.equal(get('info').open,false);
  assert.equal(get('finder').hidden,false);
  assert.equal(get('messageType').value,'missing');
  assert.deepEqual(api.job.hits.map(h=>h.i),[3,2,1,0]);
  assert.match(get('results').textContent,/封面/);
  get('results').all('.hit')[2].click();await ready(()=>get('records').all('.focused').length>0);
  assert.match(get('records').all('.focused')[0].textContent,/视频封面/);
  get('back').click();
  get('resetFilters').click();assert.equal(api.job,null);assert.equal(get('messageType').value,'');
  get('messageType').value='image';get('messageType').onchange();await ready(()=>api.job?.done);
  assert.match(get('results').textContent,/缩略图/);
  assert.match(get('results').textContent,/未勾选图片/);
  get('messageType').value='audio';get('messageType').onchange();await ready(()=>api.job?.done);
  assert.match(get('results').textContent,/无法预览，已保留原件/);
  get('closeSearch').click();
  get('coverage').click();open('unreadable').click();await ready(()=>api.job?.done);
  assert.deepEqual(api.job.hits.map(h=>h.i),[9,3]);
  get('results').all('.hit')[0].click();await ready(()=>get('records').all('.focused').length>0);
  assert.equal(get('records').all('.focused')[0].all('.issue').length,1)
 }
});
check('提示筛选支持跨页、局部范围和关键词，不误报旧版归档',async()=>{
 const data=rows(110).map((m,i)=>({...m,k:'file',text:'报告 '+i,missing:'只选择了数据库，未读取媒体文件'}));
 const {api,get}=ui([chat(1,110),chat(2,110)],()=>data,{index:{missing:220}});
 await ready(()=>api.shown.length);
 get('coverage').click();get('fields').all('button')[0].click();await ready(()=>api.job?.done);
 assert.equal(api.job.count,220);await api.goPage(1);
 assert.equal(api.job.hits[0].i,59);
 get('one').click();await ready(()=>api.job?.done);assert.equal(api.job.count,110);
 get('query').value='报告 109';await api.scan();assert.equal(api.job.count,1);
 const legacy=ui([chat(1,1)],()=>[{...rows(1)[0],text:'[文字 · 需要 Zstd 字典（编号 5）]'}],{index:{integrityVersion:undefined}});
 legacy.get('about').click();
 assert.equal(legacy.get('fields').all('button').length,0);
 legacy.get('info').close();legacy.get('findBtn').click();
 legacy.get('messageType').value='unreadable';await legacy.api.scan();
 assert.equal(legacy.api.job.count,0);
 assert.match(legacy.get('results').textContent,/标记/)
});
check('系统账号标签简化后仍能可靠区分同名聊天',async()=>{
 const make=(i,label)=>({...chat(i,1),id:i.toString(16).repeat(12)+'.'+'a'.repeat(32),account:label});
 const c1=make(1,'账户 1 · 111111'),c2=make(2,'账户 2 · 222222');
 const {api,get}=ui([c1,c2],()=>rows(1));
 await ready(()=>api.shown.length);
 assert.deepEqual(get('chats').all('.identity').map(n=>n.textContent),['账号 1','账号 2']);
 assert.equal(get('identity').textContent,'账号 1');
 get('filter').value='账号 2';get('filter').oninput();
 assert.equal(get('chats').all('.conv').length,1);
 get('details').click();assert.match(get('fields').textContent,/账号 1/);
 const collisions=ui([c1,make(2,'账户 1 · 222222'),make(3,'真实标签 · 333333')],()=>rows(1),{narrow:true});
 const shown=collisions.get('chats').all('.identity').map(n=>n.textContent);
 assert.equal(new Set(shown).size,3);
 assert.equal(shown[2],'真实标签 · 333333');
 const duplicate=ui([c1,{...c1,id:c1.id.slice(0,-1)+'b'}],()=>rows(1),{narrow:true});
 assert.equal(new Set(duplicate.get('chats').all('.identity').map(n=>n.textContent)).size,2);
 const literal=ui([c1,make(2,'账号 1')],()=>rows(1),{narrow:true});
 assert.equal(new Set(literal.get('chats').all('.identity').map(n=>n.textContent)).size,2)
});
check('查看提示不会沿用上一次停止的搜索',async()=>{
 let resume;
 const {api,get}=ui([chat(1,1)],async()=>{
  await new Promise(resolve=>{resume=resolve});
  return [{...rows(1)[0],k:'image',missing:'备份中未找到可读取的文件'}]
 },{narrow:true,index:{missing:1}});
 const open=()=>{get('about').click();get('fields').all('button')[0].click()};
 open();await ready(()=>resume);
 get('cancel').click();assert(api.job.cancelled);
 open();resume();await ready(()=>api.job?.done);
 assert.equal(api.job.count,1)
});
const chooseType=(get,kind,quick=false)=>{
 const node=get(quick?'quickChips':'chips').children.find(b=>b.dataset.kind===kind);
 assert(node);node.click()
};
const key=(events,key,target)=>events.keydown({key,target,preventDefault(){}});
const toggleMember=(get,index)=>{const input=get('memberList').all('input')[index];input.checked=!input.checked;input.onchange()};
check('仅在当前群按成员编号多选，跨会话不串号',async()=>{
 const groups=[1,2].map(i=>({...chat(i,6),kind:'group'}));
 const msgs=rows(6).map((m,i)=>({...m,who:'同名',member:i%2+1,text:i===3?'周末在岸边，带上相机':'周末'}));
 const {get,api}=ui(groups,()=>msgs);
 await ready(()=>api.shown.length>0);get('here').click();await get('people').click();
 assert.equal(get('memberList').all('input').length,2);assert.match(get('memberList').textContent,/同名 2/);
 toggleMember(get,1);get('applyPeople').click();await ready(()=>api.job?.done);
 assert.deepEqual(api.job.hits.map(h=>h.i),[5,3,1]);assert.match(get('peopleLabel').textContent,/同名 2/);
 await get('people').click();toggleMember(get,0);get('applyPeople').click();
 await ready(()=>api.job?.done);assert.equal(api.job.count,6);
 get('all').click();assert(get('people').hidden);assert.equal(api.job,null);
 get('one').click();assert.equal(get('peopleLabel').textContent,'群成员');
});
check('选择发言人时清空勾选可撤销，确认后才改变结果',async()=>{
 const c={...chat(1,4),kind:'group'};
 const list=rows(4).map((m,i)=>({...m,member:i%2+1,who:i%2?'甲':'乙'}));
 const {get,api}=ui([c],()=>list);
 await ready(()=>api.shown.length>0);chooseType(get,'text',true);await ready(()=>api.job?.done);
 await get('people').click();
 assert.equal(get('allPeople').disabled,true);
 assert.equal(get('applyPeople').textContent,'不限发言人');
 toggleMember(get,0);
 assert.match(get('applyPeople').textContent,/只看选中的 1 人/);
 get('applyPeople').click();await ready(()=>api.job?.done);
 assert.equal(api.job.count,2);
 const selected=get('peopleLabel').textContent;
 await get('people').click();get('allPeople').click();
 assert(get('personDialog').open);assert.equal(get('allPeople').disabled,true);
 assert(get('memberList').all('input').every(box=>!box.checked));
 assert.equal(api.job.count,2);
 get('cancelPeople').click();assert.equal(get('peopleLabel').textContent,selected);
 await get('people').click();get('allPeople').click();get('applyPeople').click();await ready(()=>api.job?.done);
 assert.equal(api.job.count,4);assert.equal(get('messageType').value,'text');
});
check('最后七天标明消息截止日，预填日期不自动提交',async()=>{
 const c={...chat(1,1),latest:new Date(2025,11,2,12).getTime()/1000};
 const {get,api}=ui([c],()=>[{...rows(1)[0],t:c.latest}]);
 await ready(()=>api.shown.length);get('here').click();get('dates').click();
 assert.match(get('lastWeek').textContent,/截至 2025-12-02/);
 get('lastWeek').click();assert.equal(get('startDate').value,'2025-11-26');
 assert.equal(get('endDate').value,'2025-12-02');assert(get('dateDialog').open);
 assert.equal(api.job,null);get('closeDates').click();
});
check('日期、成员、类型、多个词和原聊天逐层返回',async()=>{
 const group={...chat(1,7),kind:'group'},d=(day,h=0,m=0,s=0)=>new Date(2026,2,day,h,m,s).getTime()/1000;
 const msgs=rows(7).map((m,i)=>({...m,t:[d(7,23,59,59),d(8),d(8,3),d(8,12),d(9,8),d(9,23,59,59),d(10)][i],
   member:i===2?2:1,who:i===2?'阿远':'小林',k:i===3?'other':'text',text:i===4?'只有相机':'周末在岸边，带上相机'}));
 const {get,api,events}=ui([group],()=>msgs);
 await ready(()=>api.shown.length>0);chooseType(get,'text',true);
 await ready(()=>api.job?.done);get('dates').click();get('dateRange').click();
 get('startDate').value='2026-03-08';get('endDate').value='2026-03-07';get('endDate').oninput();assert(get('applyDates').disabled);
 get('endDate').value='2026-03-09';get('endDate').oninput();get('applyDates').click();
 await ready(()=>api.job?.done);await get('people').click();toggleMember(get,0);get('applyPeople').click();
 await ready(()=>api.job?.done);get('query').value='相机　周末';await api.scan();
 assert.deepEqual(api.job.hits.map(h=>h.i),[5,1]);
 assert.equal(get('results').all('mark').length,4);
 get('results').scrollTop=170;get('results').all('.hit')[0].click();await ready(()=>get('records').all('.focused').length);
 assert.equal(get('records').all('mark').length,2);
 assert(get('app').classList.contains('context'));key(events,'Escape',get('messages'));
 assert(get('app').classList.contains('searching'));assert.equal(get('results').scrollTop,170);
 assert.equal(get('query').value,'相机　周末');assert.equal(get('peopleLabel').textContent,'小林');
 get('clear').click();await ready(()=>api.job?.done);
 assert.deepEqual(api.job.hits.map(h=>h.i),[5,4,1]);
 get('dates').click();get('singleDay').click();get('applyDates').click();
 await ready(()=>api.job?.done);assert.deepEqual(api.job.hits.map(h=>h.i),[1]);
 get('resetFilters').click();assert.equal(api.job,null);assert.equal(get('peopleLabel').textContent,'群成员')
});
check('旧网页提示同名限制，不把系统和本人合并到昵称',async()=>{
 const c={...chat(1,4),kind:'group'};
 const msgs=rows(4).map((m,i)=>({...m,who:'我',me:i===0,k:i===1?'system':'text'}));
 const {get,api}=ui([c],()=>msgs,{index:{integrityVersion:undefined}});
 await ready(()=>api.shown.length);get('here').click();await get('people').click();
 assert.match(get('memberInfo').textContent,/同名/);assert.equal(get('memberList').all('input').length,3);
 toggleMember(get,0);get('applyPeople').click();await ready(()=>api.job?.done);
 assert.deepEqual(api.job.hits.map(h=>h.i),[3,2])
});
check('图库翻页、空格收起和返回后仍在同一张，不混入另一人的图片',async()=>{
 const c={...chat(1,1202),kind:'group'};
 const {get,api,events}=ui([c],(_,part)=>rows(part===2?2:600,part*600).map((m,i)=>({
   ...m,who:i%2?'A':'B',member:i%2+1,k:'image',text:'[图片]',src:'media/'+c.id+'/'+(part*600+i)+'.jpg'})));
 await ready(()=>api.shown.length);chooseType(get,'image',true);await ready(()=>api.job?.done);
 await get('people').click();toggleMember(get,0);get('applyPeople').click();await ready(()=>api.job?.done);
 assert.equal(api.job.count,601);assert.equal(get('results').all('.tile').length,50);
 const tile=get('results').all('.tile')[49];tile.click();
 assert.equal(get('imageCount').textContent,'50 / 601');
 key(events,'ArrowRight',get('large'));await ready(()=>get('imageCount').textContent==='51 / 601');
 assert.match(get('large').src,/\/1101\.jpg$/);
 assert.equal(get('page').textContent,'2 / 13');
 key(events,' ',get('large'));assert(!get('light').open);
 key(events,' ',get('results'));assert(get('light').open);
 get('imageContext').click();await ready(()=>api.shown.some(p=>p.c===1&&p.i===501));
 assert.equal(get('backLabel').textContent,'返回图片列表');get('back').click();
 assert.equal(get('page').textContent,'2 / 13');assert.equal(get('results').all('.chosen').length,1);
 get('page').click();get('pageNumber').value='13';get('goPage').click();await ready(()=>api.job.hits.length===1);
 assert.equal(api.job.hits[0].i,1);assert.equal(get('next').disabled,true)
});
check('语音结果可直接试听、换条件立即停止',async()=>{
 const c=chat(1,2),data=rows(2);Object.assign(data[1],{k:'audio',src:'media/'+c.id+'/tone.mp3',text:'[语音]'});
 const {get,api}=ui([c],()=>data);await ready(()=>api.shown.length);
 chooseType(get,'audio',true);await ready(()=>api.job?.done);
 const audio=get('results').all('audio')[0];let paused=false;
 audio.paused=true;audio.play=async()=>{};audio.pause=()=>{paused=true};get('results').all('.voice')[0].click();
 assert.equal(audio.src,data[1].src);chooseType(get,'text');assert(paused);await ready(()=>api.job?.done)
});
check('网页结果只用归档内且属于该会话的媒体，链接和代码不执行',async()=>{
 const c=chat(1,6),msgs=rows(6);
 Object.assign(msgs[0],{k:'image',src:'media/'+sid(2)+'/wrong.jpg',raw:'media/'+sid(2)+'/raw.bin'});
 Object.assign(msgs[1],{k:'image',src:'https://example.invalid/x.png',poster:'../test.jpg'});
 Object.assign(msgs[2],{k:'sticker',src:'media/'+c.id+'/1.jpg'});
 Object.assign(msgs[3],{k:'other',text:'[链接] <img onerror=void>'});
 Object.assign(msgs[4],{k:'other',text:'[小程序] 演示'});
 Object.assign(msgs[5],{k:'other',text:'[红包] 演示'});
 const {get,api}=ui([c],()=>msgs);await ready(()=>api.shown.length);
 for(const kind of ['image','sticker','link','applet','payment']){
  get('messageType').value=kind;await api.scan();
  assert.equal(api.job.count,kind==='image'?2:1);
  assert.equal(get('results').all('img').length,0);assert.equal(get('results').all('a').length,0);
  if(kind==='image'){
   get('results').all('.tile')[0].click();assert(get('large').hidden);assert.equal(get('tools').all('a').length,0);get('light').close()
  }
 }
});
check('长消息单独查看全文，按空格返回保留关键词',async()=>{
 const c=chat(1,1),m={...rows(1)[0],text:'a'.repeat(5000)+'找到了'+'b'.repeat(3000)};
 const {get,api,events}=ui([c],()=>[m]);get('findBtn').click();get('query').value='找到了';await api.scan();
 const read=get('results').all('button').find(b=>b.textContent==='查看全文');read.click();
 await ready(()=>get('fullBody').textContent.length===m.text.length);
 assert.equal(get('fullBody').all('mark')[0].textContent,'找到了');
 key(events,' ',get('fullBody'));assert(!get('fullText').open);assert.equal(get('query').value,'找到了')
});
check('连续向后和向前滚动最多保留三页，切换搜索丢弃旧窗口',async()=>{
 const {get,api}=ui([chat(1,450)],()=>rows(450));
 get('here').click();get('query').value='消息';await api.scan();
 const pane=get('results');
 for(let n=1;n<=6;n++){
  pane.scrollTop=pane.scrollHeight-pane.clientHeight;
  pane.onscroll();await ready(()=>api.job.sections?.at(-1).number===n&&!api.job.loading);
  assert(pane.all('.hit').length<=150);
  const positions=api.job.sections.flatMap(s=>s.rows.map(h=>h.ordinal));
  assert(positions.every((x,i)=>x===positions[0]+i))
 }
 await api.goPage(-1);
 assert.equal(pane.all('.hit').length,50);
 get('query').value='消息 449';await api.scan();
 assert.equal(pane.all('.hit').length,1);assert.match(pane.textContent,/449/)
});
check('窄窗口从聊天列表搜索后只需一次返回，未勾选媒体有说明',async()=>{
 const c=chat(1,1),data=[{...rows(1)[0],k:'audio',missing:'未勾选此类文件',text:'[语音]'}];
 const {get,api}=ui([c],()=>data,{narrow:true});
 get('mobileSearch').click();chooseType(get,'audio');await ready(()=>api.job?.done);
 assert.match(get('report').textContent,/没有勾选语音/);
 get('results').all('.hit')[0].click();await ready(()=>get('records').all('.focused').length);
 get('back').click();assert.equal(get('closeLabel').textContent,'返回列表');
 get('closeSearch').click();
 assert(!get('app').classList.contains('showChat'));assert(!get('app').classList.contains('searching'))
});
check('单聊天的中文媒体路径按用途隔离，不能读取其他目录或网络内容',async()=>{
 const source=rows(7),prefix='聊天文件/附件/2026-11-28 16-10-00 · 000610 · ';
 const valid=prefix+'周末路线.txt';
 for(const [i,path] of [valid,'../'+valid,prefix+'%2f.txt',prefix+'a#.txt','file:///not-local.txt',
    valid.replace('附件','图片'),prefix+'nested/name.txt'].entries()){
  Object.assign(source[i],{k:'file',name:'周末路线.txt',src:path})
 }
 const {get,api}=ui([chat(1,source.length)],()=>source,{index:{layout:'single'}});
 await ready(()=>api.shown.length);
 const links=get('records').all('a');
 assert.equal(links.length,1);
 assert.equal(links[0].href,valid);
 assert.equal(links[0].target,'_blank');
 assert.equal(links[0].download,'周末路线.txt');
 chooseType(get,'file',true);await ready(()=>api.job?.done);
 assert.equal(get('results').all('a').length,1);
 const invalid=ui([chat(1,1),chat(2,1)],()=>source,{index:{layout:'single'}});
 assert.equal(invalid.get('chats').all('.conv').length,0);
});
check('总网页跨文件夹搜索，同名聊天各自使用本地图片和附件',async()=>{
 const index={layout:'batch',integrityVersion:2};
 const a={...chat(1,3),folder:'小林 · 单聊',avatar:'归档资料（请保留）/头像/'+'b'.repeat(32)+'.png'};
 const b={...chat(2,3),folder:'小林 · 单聊（2）',avatar:a.avatar};
 const file='聊天文件/附件/2026-11-28 16-10-00 · 000001 · 周末路线.txt';
 const photo='聊天文件/图片/2026-11-28 16-10-00 · 图片 · 000002.png';
 const data=rows(3);
 Object.assign(data[0],{k:'file',text:'周末路线.txt',name:'周末路线.txt',src:file});
 Object.assign(data[1],{k:'image',src:photo});
 Object.assign(data[2],{k:'file',text:'跨文件夹',src:b.folder+'/'+file});
 const {get,api}=ui([a,b],()=>data,{index});
 await ready(()=>api.shown.length);
 assert.deepEqual(get('chats').all('img').map(i=>i.src),[a.folder+'/'+a.avatar,b.folder+'/'+b.avatar]);
 for(const [i,c] of [a,b].entries()){
  if(i){get('chats').all('.conv')[i].click();await ready(()=>api.active?.id===c.id&&api.shown.length)}
  assert.deepEqual(get('records').all('a').map(n=>n.href),[c.folder+'/'+file]);
  assert(get('records').all('img').some(n=>n.src===c.folder+'/'+photo));
  get('details').click();assert(get('fields').textContent.includes(c.folder));get('closeInfo').click()
 }
 get('findBtn').click();get('query').value='周末路线';await api.scan();
 assert.equal(api.job.count,2);
 assert.deepEqual(get('results').all('a').map(a=>a.href).sort(),[a.folder+'/'+file,b.folder+'/'+file].sort())
});
check('总网页拒绝路径注入、同名目录和错误的汇总版本',()=>{
 for(const folder of ['../外部 · 单聊','%2e%2e · 群聊','a\\b · 群聊','https://example.invalid/a · 单聊','a#1 · 单聊',' ./ · 群聊','A · 群聊','a · 群聊','',null,0]){
  const {get}=ui([{...chat(1,1),folder:'a · 群聊'},{...chat(2,1),folder}],()=>assert.fail('不能读取分块'),
   {index:{layout:'batch',integrityVersion:2}});
  assert.equal(get('chats').all('.conv').length,0)
 }
 const legacy=ui([{...chat(1,1),folder:'a · 群聊'}],()=>assert.fail('不能读取分块'),{index:{layout:'batch'}});
 assert.equal(legacy.get('chats').all('.conv').length,0)
});
(async()=>{
 let failed=0;
 for(const [label,fn] of checks){
  try{await fn()}catch(err){failed++;console.error('FAIL',label,err.stack)}
 }
 if(failed)process.exitCode=1;
 else console.log('PASS 阅读器交互与异常保护 '+checks.length+' 组。')
})();
