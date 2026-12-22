#!/usr/bin/env python3
"""Offline iPhone media fixture and black-box test. Python 3.9+, no pip packages.

  python3 -I -B test_media.py           # build/verify MediaDemo
  python3 -I -B test_media.py --test    # run the exporter, verify all and selected exports
  python3 -I -B test_media.py --check   # recheck newest full export in MediaTestOutput

All IDs, people, utterances, images and sounds are synthetic. The only source used
for an export is the generated fixture. No personal backups are discovered.
"""
import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
DEMO = HERE / "MediaDemo"
OUT = HERE / "MediaTestOutput"
CLI = HERE / "src" / "wechat_txt.py"
DOMAIN = "AppDomain-com.tencent.xin"
GROUP = "8031001@chatroom"
LIN, TAO, ZHOU = "wxid_demo_lin", "wxid_demo_tao", "wxid_demo_zhou"
ACCOUNTS = ("wxid_demo_orange", "wxid_demo_blue")
TITLE = "海边散步队"
NAMES = {GROUP: TITLE, LIN: "林晓", TAO: "陶陶", ZHOU: "阿舟"}
STAMP = datetime(2026, 11, 28, 16, 0, tzinfo=timezone(timedelta(hours=-8)))
MARKER = "SyntheticMediaDemo-v2"
ROUTE = "周六散步路线\n14:00 海星码头集合\n14:20 看帆船\n15:00 灯塔下喝热可可\n"
W, H = 640, 360


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def md5(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def base(account):
    return "Documents/" + md5(ACCOUNTS[account]) + "/"


def fid(key):
    return hashlib.sha1((DOMAIN + "-" + key).encode()).hexdigest()


def media_key(account, person, folder, stem):
    return base(account) + folder + "/" + md5(person) + "/" + stem


def path_in_backup(root, key):
    f = fid(key)
    return root / f[:2] / f


def scene(t, dusk=False):
    """Procedural sailboat scene, RGB24. A frame of our synthetic camera roll."""
    pixels = bytearray(W * H * 3)

    def fill(y, a, b, rgb):
        a, b = max(0, round(a)), min(W, round(b))
        if a < b and 0 <= y < H:
            pixels[3*(y*W+a):3*(y*W+b)] = bytes(rgb) * (b-a)

    for y in range(H):
        if y < 201:
            lo = (97, 111, 167) if dusk else (90, 169, 207)
            hi = (255, 168, 133) if dusk else (255, 232, 188)
            f = y/200
        else:
            lo = (38, 112, 138) if dusk else (47, 151, 164)
            hi = (41, 65, 111) if dusk else (19, 76, 111)
            f = (y-201)/159
        fill(y, 0, W, tuple(round(a*(1-f) + b*f) for a,b in zip(lo,hi)))
    sun = 132 if dusk else 469
    for dy in range(-47, 48):
        rx = math.sqrt(47**2 - dy**2)
        fill(116+dy, sun-rx, sun+rx, (255, 235, 158))
    for x, y in ((64,77), (344,99), (530,46)):
        x += 10*t
        for dx, r in ((0,11),(16,20),(40,14)):
            for dy in range(-r, 1):
                half = math.sqrt(r*r - dy*dy)
                fill(y+dy, x+dx-half, x+dx+half, (255, 248, 228))
    for dy in range(42):
        fill(162+dy, 0, 42+dy*2.5+7*math.sin(dy*.18), (42,104,122))
        fill(162+dy, W-30-dy*3.1-9*math.sin(dy*.14), W, (65,128,135))
    for j in range(88):
        x = (j*173 + 9*t*(j%5 + 1)) % (W+64) - 50
        fill(208+j*69%149, x, x+12+j%38, (114,186,188))
    for j in range(26):
        x = sun+19*math.sin(j*2+5*t)
        fill(208+j*5, x-17-j%6, x+12+j%9, (255, 215, 155))
    x = (412 if dusk else 160) + 110*t
    y = 256 + round(3*math.sin(t*4*math.pi))
    for j in range(112):
        fill(y-124+j, x-2, x+2, (64,61,77))
        fill(y-118+j, x+5, x+5+j*.71, (255,247,218))
        if j > 20:
            fill(y-118+j, x-5-(j-20)*.62, x-5, (242, 114, 82))
    for j in range(10):
        fill(y-126+j, x-j*2-8, x+2, (185, 56, 56))
    for j in range(19):
        fill(y-4+j, x-72+j, x+91-j*1.45, (27,45,66) if j > 4 else (255,185,94))
    for j in range(8):
        fill(y+17+j*4, x-51+j*6, x+48-j*4, (65,153,169))
    return pixels


def samples():
    """Four bright marimba-like notes, 3s mono signed PCM."""
    seq = [523.25, 659.26, 783.99, 1046.50, 783.99, 659.26]
    pcm = array.array("h")
    for i in range(3*24000):
        seconds = i/24000
        dt = seconds % .5
        phase = 2*math.pi*seq[int(seconds*2)]*dt
        envelope = min(1, dt*100, (.5-dt)*35)*math.exp(-4*dt)
        pcm.append(round(7900*envelope*(math.sin(phase)+.21*math.sin(2*phase))))
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def mascot(style, frame=None):
    """Draw original animal portraits, plus a transparent looping bunny sticker."""
    # Colors vary across accounts, even for a shared contact.
    bg, fur, ears = (
        ("9ed8d2", "ffb55c", "cat"), ("ffc2b3", "fff9e6", "bunny"),
        ("b9c9f8", "b48673", "bear"), ("ffe590", "8596bf", "cat"),
        ("c6d9aa", "f7cba5", "bear"), ("d1c3e8", "ffe5bb", "bunny"),
    )[style]
    side = 192
    pixels = bytearray((bytes.fromhex(bg + "ff") if frame is None else bytes(4)) * side**2)

    def oval(x, y, w, h, color):
        rgba = bytes.fromhex(color + "ff")
        for row in range(max(0,math.ceil(y-h)), min(side,math.floor(y+h)+1)):
            span = w * math.sqrt(max(0, 1-((row-y)/h)**2))
            a, b = max(0,round(x-span)), min(side,round(x+span))
            if b>a:
                pixels[(row*side+a)*4:(row*side+b)*4] = rgba * (b-a)

    if frame is None:
        x, y, scale, jump = 96, 114, 1.08, 0
    else:
        t = frame / 24
        jump = 4*t*(1-t)
        x, y, scale = 96 + 8*math.sin(math.tau*t), 132 - 38*jump, .82
        oval(96, 179, 48-18*jump, 6-2*jump, "c4cec9")
    ink, pink = "3e3042", "f69089"
    squeeze = .83 + min(jump*1.35,.22) if frame is not None else 1

    def dot(dx, dy, w, h, color):
        oval(x+dx*scale, y+dy*scale*squeeze, w*scale, h*scale*squeeze, color)

    for d in (-1, 1):
        if ears == "bunny":
            dot(d*30, -53, 17, 46, fur)
            dot(d*30, -59, 8, 31, pink)
        elif ears == "cat":
            for j in range(48):
                dot(d*(49-.21*j), j-65, 3+j*.51, 2, fur)
                if j>13:
                    dot(d*(49-.21*j), j-65, (j-13)*.38, 1, pink)
        else:
            dot(d*46, -38, 23, 23, fur)
            dot(d*46, -38, 13, 13, pink)
        if frame is not None:
            dot(d*70, 29-39*jump, 16, 13, fur)
    dot(0, 0, 65, 53, fur)
    for d in (-1, 1):
        dot(d*24, -6, 6, 1.5 if frame in (0, 1, 23) else 8, ink)
        if frame not in (0, 1, 23):
            dot(d*24-1, -9, 2, 2, "ffffff")
        dot(d*39, 10, 11, 6, pink)
        dot(d*7, 10, 9, 8, ink)
        dot(d*7, 8, 7.5, 7, fur)
    dot(0, 6, 5, 3.5, ink)
    return pixels


def make_assets(tmp):
    ff = "/opt/homebrew/bin/ffmpeg"
    if not Path(ff).is_file():
        ff = shutil.which("ffmpeg")
    require(ff, "ffmpeg is required only when building the synthetic demo")

    def run(src, *args):
        return subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-nostdin", *args],
                              cwd=tmp, input=src, stdout=subprocess.PIPE, check=True).stdout
    raw = ["-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "20", "-i", "pipe:0"]
    assets = {}
    for name, width, dusk in [("hd",640,False), ("mid",320,False), ("thumb",112,False),
                              ("evening",640,True), ("tiny",112,True)]:
        assets[name] = run(scene(.4, dusk), *raw, "-frames:v", "1", "-vf", f"scale={width}:-2",
                           "-vcodec", "mjpeg", "-q:v", "2", "-f", "image2pipe", "pipe:1")
    assets["audio"] = run(samples(), "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "pipe:0",
                          "-codec:a", "libmp3lame", "-b:a", "80k", "-f", "mp3", "pipe:1")
    (tmp/"notes.mp3").write_bytes(assets["audio"])
    run(b"".join(scene(i/60) for i in range(60)), *raw, "-i", "notes.mp3", "-t", "3",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast", "-crf", "19",
        "-c:a", "aac", "-movflags", "+faststart", "boat.mp4")
    assets["video"] = (tmp/"boat.mp4").read_bytes()
    rgba = ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", "192x192", "-r", "20", "-i", "pipe:0"]
    for style, key in enumerate([(0, LIN), (0, TAO), (0, ZHOU), (1, LIN),
                                 (0, ACCOUNTS[0]), (1, ACCOUNTS[1])]):
        assets[key] = run(mascot(style), *rgba, "-vf", "scale=96:96:flags=lanczos",
                          "-frames:v", "1", "-vcodec", "png", "-f", "image2pipe", "pipe:1")
    assets[0,GROUP] = run(scene(.55), *raw, "-vf", "crop=240:240:100:80,scale=96:96",
                          "-frames:v", "1", "-vcodec", "png", "-f", "image2pipe", "pipe:1")
    animation = b"".join(mascot(1, i) for i in range(24))
    assets["sticker"] = run(animation, *rgba, "-filter_complex",
                            "split[a][b];[a]palettegen=reserve_transparent=1[p];"
                            "[b][p]paletteuse=dither=none", "-loop", "0", "-f", "gif", "pipe:1")
    return assets


def file_message(name, data):
    return ("<msg><appmsg><title>" + escape(name) + "</title><type>6</type><appattach>"
            f"<totallen>{len(data)}</totallen><fileext>txt</fileext></appattach></appmsg></msg>")


def reply_message(title,kind,quote):
    return ("<msg><appmsg><title>" + escape(title) + "</title><type>57</type>"
            f"<refermsg><type>{kind}</type><content>" + escape(quote) +
            "</content></refermsg></appmsg></msg>")


def rows(account, peer, sticker_md5):
    # Most recent conversation spans exactly two chunks (600+12).
    if peer == GROUP:
        places = ["码头", "灯塔", "白石滩", "栈桥", "松林", "咖啡店", "渡口", "书店", "公园", "小海湾"]
        for day in range(100):
            date = (STAMP - timedelta(days=100-day)).strftime("%m 月 %d 日")
            place = places[day % len(places)]
            yield LIN, 1, f"{date}，今天去{place}吗？"
            yield None, 1, f"好呀，我下午 {1+day%4} 点到。"
            yield TAO, 1, ["我带了饼干。","要不要一起喝杯茶？","带上相机吧。","今天海面真平静。"][day % 4]
            yield None, 1, ["好，等我一下～","已经出门啦。","路上见！"][day % 3]
            yield LIN, 1, f"我在{place}旁边等你。"
            yield None, 1, "下一站，海星码头。" if day == 99 else "到啦，看到你了。"
        yield TAO, 1, "今天天气真好，一起散步吗？"
        yield LIN, 1, "好呀，刚好拍到了小船。"
        yield LIN, 3, '<msg><img length="123"/></msg>'
        yield None, 49, reply_message("红色的帆好亮！这艘船是不是叫柚子号？",3,'<msg><img length="123"/></msg>')
        yield TAO, 49, reply_message("是的，我还拍了一小段视频。",49,
                                    "<msg><appmsg><title>红色的帆好亮！这艘船是不是叫柚子号？</title><type>57</type></appmsg></msg>")
        yield TAO, 43, '<msg><videomsg playlength="3"/></msg>'
        yield TAO, 47, f'<msg><emoji md5="{sticker_md5}" type="2"/></msg>'
        yield None, 34, '<msg><voicemsg voicelength="3000"/></msg>'
        yield LIN, 1, "又迷路了[捂脸] 明天再走一圈？我把路线写好啦[旺柴]"
        yield LIN, 49, file_message("周末路线.txt", ROUTE.encode())
        yield TAO, 1, "搜「蓝莓灯塔」就能找到这次计划。"
        yield None, 1, "收到，明天下午两点见！⛵"
    elif peer == LIN and account == 0:
        yield LIN, 1, "你之前拍的两张照片还在吗？"
        yield LIN, 3, "<msg><img/></msg>"            # thumbnail only
        yield LIN, 3, "<msg><img/></msg>"            # same ID exists in other account
        yield None, 1, "第二张好像过期了。"
        yield LIN, 49, file_message("旧笔记.txt", b"missing")
        yield None, 1, "没事，下次再拍。"
    elif peer == LIN:
        yield LIN, 1, "晚霞相册，今天是橘子色的海。"
        yield LIN, 3, "<msg><img/></msg>"
        yield LIN, 3, "<msg><img/></msg>"
        yield None, 1, "这张留着当壁纸。"
        yield LIN, 49, file_message("晚霞笔记.txt", "紫色晚霞，仅在第二个账号。".encode())
    else:
        yield ZHOU, 1, "沿岸的风是不是很大？"
        yield None, 1, "还好，听听这段。"
        yield None, 34, '<msg><voicemsg voicelength="3000"/></msg>'
        yield ZHOU, 1, "我上次拍的那段视频找到了吗？"
        yield ZHOU, 43, '<msg><videomsg playlength="3"/></msg>'  # poster only


CHATS = ((0, GROUP), (0, LIN), (0, ZHOU), (1, LIN))


def messages(a, p, sticker_md5):
    minutes_ago = CHATS.index((a,p))*1440
    for n, (sender, typ, msg) in enumerate(rows(a,p,sticker_md5), 1):
        if p == GROUP and sender:
            msg = sender + ":\n" + msg
        if p == GROUP and n <= 600:
            dt = STAMP - timedelta(days=100-(n-1)//6) + timedelta(minutes=(n-1)%6)
        else:
            dt = STAMP + timedelta(minutes=(n-600 if p==GROUP else n)-minutes_ago)
        yield (1,n,90000000000 + CHATS.index((a,p))*10000+n,int(dt.timestamp()),msg,2,0,typ,int(bool(sender)))


def remark(user):
    def string(i, value):
        data = value.encode()
        assert len(data)<128
        return bytes([i*8+2, len(data)]) + data
    nick = "晓晓" if user == LIN else NAMES[user]
    return string(1,nick) + (string(2,"lin_demo") + string(3,"林晓") if user == LIN else b"")


def dbfile(path, statements):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(path))
    try:
        for sql, params in statements:
            if params is None:
                db.execute(sql)
            else:
                db.executemany(sql,params)
        db.commit()
    finally:
        db.close()


def build(root, tmp):
    assets = make_assets(tmp)
    keys = []

    def reserve(key):
        keys.append(key)
        path = path_in_backup(root,key)
        path.parent.mkdir(exist_ok=True, parents=True)
        return path

    sticker_md5 = hashlib.md5(assets["sticker"]).hexdigest()
    reserve(base(0) + "Emoticon/" + sticker_md5 + ".gif").write_bytes(assets["sticker"])
    for a in range(2):
        peers = [p for account,p in CHATS if a==account]
        folks = list(dict.fromkeys(peers + ([TAO] if a==0 else [])))
        for p in folks + [ACCOUNTS[a]]:
            reserve(base(a) + "HeadImg/" + md5(p) + ".pic").write_bytes(assets[a,p])
        dbbase = base(a) + "DB/"
        dbfile(reserve(dbbase + "WCDB_Contact.sqlite"), [
            ("CREATE TABLE Friend(userName TEXT PRIMARY KEY,type INTEGER,dbContactRemark BLOB,"
             "dbContactChatRoom BLOB,certificationFlag INTEGER)", None),
            ("INSERT INTO Friend VALUES(?,?,?,?,?)",
             [(p, 2 if p==GROUP else 3, remark(p), None,0) for p in folks])])
        dbfile(reserve(dbbase + "session.sqlite"), [
            ("CREATE TABLE SessionAbstract(m_nsUserName TEXT PRIMARY KEY,m_uLastTime INTEGER)", None),
            ("INSERT INTO SessionAbstract VALUES(?,?)",
             [(p,max(row[3] for row in messages(a,p,sticker_md5))) for p in peers])])
        # Include both the primary database and a second message store.
        for filename in ("MM.sqlite","message_1.sqlite"):
            sql = [("CREATE TABLE Metadata(version INTEGER)",None)]
            for p in peers:
                if (p == GROUP) != (filename == "message_1.sqlite"):
                    continue
                table = "Chat_" + md5(p)
                sql.append((f"CREATE TABLE {table}(TableVer INTEGER,MesLocalID INTEGER PRIMARY KEY,"
                            "MesSvrID INTEGER,CreateTime INTEGER,Message TEXT,Status INTEGER,"
                            "ImgStatus INTEGER,Type INTEGER,Des INTEGER)",None))
                sql.append((f"INSERT INTO {table} VALUES(?,?,?,?,?,?,?,?,?)",messages(a,p,sticker_md5)))
            dbfile(reserve(dbbase+filename),sql)

    for a,p,folder,filename,data in [
        (0,GROUP,"Img","603.pic_hd",assets["hd"]),
        (0,GROUP,"Img","603.pic",assets["mid"]),
        (0,GROUP,"Img","603.pic_thum",assets["thumb"]),
        (0,GROUP,"Video","606.mp4",assets["video"]),
        (0,GROUP,"Video","606.video_thum",assets["thumb"]),
        (0,GROUP,"Audio","608.aud",assets["audio"]),
        (0,GROUP,"OpenData","610.txt",ROUTE.encode()),
        (0,LIN,"Img","2.pic_thum",assets["tiny"]),
        (0,ZHOU,"Audio","3.aud",assets["audio"]),
        (0,ZHOU,"Video","5.video_thum",assets["tiny"]),
        (1,LIN,"Img","2.pic",assets["evening"]),
        (1,LIN,"Img","3.pic",assets["evening"]),
        (1,LIN,"OpenData","5.txt","紫色晚霞，仅在第二个账号。".encode()),
        (0,LIN,"Img","30.pic",assets["evening"]),  # never match 3 by prefix
        (0,LIN,"OpenData","50.txt",b"DO-NOT-EXPORT"),  # never match 5 by prefix
    ]:
        reserve(media_key(a,p,folder,filename)).write_bytes(data)
    dbfile(root/"Manifest.db",[
        ("CREATE TABLE Files(fileID TEXT PRIMARY KEY,domain TEXT,relativePath TEXT,flags INTEGER,file BLOB)",None),
        ("INSERT INTO Files VALUES(?,?,?,1,NULL)",[(fid(k),DOMAIN,k) for k in keys])])
    now = STAMP.astimezone(timezone.utc).replace(tzinfo=None)+timedelta(hours=1)
    for name,fields in [
        ("Manifest",{"IsEncrypted":False,"Version":"10.0","Date":now,"Applications":{"com.tencent.xin":{}}}),
        ("Status",{"SnapshotState":"finished","BackupState":"new","IsFullBackup":True,"Date":now}),
        ("Info",{"Display Name":"模拟手机","Device Name":"模拟手机","Last Backup Date":now,
                 "Product Version":"18.5","Unique Identifier":MARKER,"Installed Applications":["com.tencent.xin"]})]:
        (root/(name+".plist")).write_bytes(plistlib.dumps(fields,fmt=plistlib.FMT_BINARY))


def fixture():
    require(not DEMO.is_symlink() and not OUT.is_symlink(), "Refusing to follow symlink")
    if not DEMO.exists():
        DEMO.mkdir()
        with tempfile.TemporaryDirectory(dir=DEMO) as tmp:
            build(DEMO,Path(tmp))
    info = plistlib.loads((DEMO/"Info.plist").read_bytes())
    require(info.get("Unique Identifier")==MARKER, "Not this test's synthetic backup")
    db = sqlite3.connect((DEMO/"Manifest.db").as_uri()+"?mode=ro",uri=True)
    try:
        files = db.execute("SELECT relativePath,fileID FROM Files").fetchall()
        require(len(files)==31, f"Manifest contains {len(files)} entries, expected 31")
        for key, fileid in files:
            original = path_in_backup(DEMO,key)
            require(fid(key)==fileid and original.is_file() and original.stat().st_size>0, key)
    finally:
        db.close()
    print("Synthetic backup:",DEMO,flush=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def sticker_info():
    db = sqlite3.connect((DEMO/"Manifest.db").as_uri()+"?mode=ro",uri=True)
    try:
        (key,), = db.execute("SELECT relativePath FROM Files WHERE relativePath LIKE ?",
                             (base(0) + "Emoticon/%.gif",)).fetchall()
    finally:
        db.close()
    source = path_in_backup(DEMO, key)
    gif = source.read_bytes()
    checksum = hashlib.md5(gif).hexdigest()
    require(gif.startswith(b"GIF89a") and gif.count(b"\x21\xf9\x04") >= 2,
            "Demo sticker must be animated")
    require(key==base(0) + "Emoticon/" + checksum + ".gif", "Sticker checksum mismatch")
    return checksum, source


def snapshot():
    return {f.relative_to(DEMO): (digest(f), f.stat().st_mtime_ns)
            for f in DEMO.rglob("*") if f.is_file()}


def data_area(root):
    if (root/"01 打开全部聊天记录.html").is_file():return "汇总资料（请保留）"
    return "归档资料（请保留）" if (root/"01 打开聊天记录.html").is_file() else "data"


def read_index(root):
    source = (root/data_area(root)/"index.js").read_text("utf-8-sig")
    payload = re.fullmatch(r"\s*window\.WXIndex\s*=\s*(\{.*\})\s*;?\s*",source,re.S)
    require(payload, "Expected window.WXIndex JSON")
    value = json.loads(payload[1])
    require(value["version"]==2, "Unexpected viewer version")
    return value["chats"]


def inside(root, item):
    target = (root/item).resolve()
    require(root.resolve() in target.parents and target.is_file(), f"Invalid export path: {item}")
    return target


def read_chat(root, c):
    sid = c["id"]
    require(re.fullmatch(r"[A-Za-z0-9_.-]+",sid) and sid not in (".",".."), "Unsafe chat id")
    result = []
    for i in range(c["chunks"]):
        js = inside(root,f"{data_area(root)}/{sid}/{i}.js").read_text("utf-8-sig")
        match = re.fullmatch(r"\s*window\.WXChunk\s*\((.*)\)\s*;?\s*",js,re.S)
        require(match, f"Not a WXChunk call: {sid}/{i}")
        chat_id, index, part = json.loads("[" + match[1] + "]")
        require(chat_id==sid and index==i, f"Bad chunk identifier for {sid}/{i}")
        require(len(part)==min(600,c["count"]-600*i), f"Wrong boundary: {sid}/{i}")
        result.extend(part)
    require(len(result)==c["count"], f"Count mismatch for {sid}")
    for n, msg in enumerate(result,1):
        for field in ("src","poster","raw"):
            link = msg.get(field)
            if link:
                asset = inside(root,link)
                folder = "stickers" if msg.get("k")=="sticker" and field=="src" else sid
                area=("media",folder)
                if data_area(root)!="data":
                    kind={"image":"图片","audio":"语音","video":"视频","file":"附件","sticker":"表情包"}[msg["k"]]
                    area=(data_area(root),"视频封面") if field=="poster" else ("聊天文件","原始文件" if field=="raw" else kind)
                require(asset.relative_to(root).parts[:2]==area, f"Cross-chat link: {link}")
                require(asset.stat().st_size>0, f"Empty file: {link}")
        require(isinstance(msg.get("me"),bool), f"Direction missing at {sid}/{n}")
    return result


def check(root, only=None):
    root = root.resolve()
    if data_area(root)=="汇总资料（请保留）":
        require(only is None, "Nested batch")
        overview = read_index(root)
        require(len(overview)==len(CHATS)==len({c["id"] for c in overview}), "Incomplete overview")
        actual = {}
        sticker, _ = sticker_info()
        for a,p in CHATS:
            count = len(list(messages(a,p,sticker)))
            c, = [item for item in overview if item["name"]==NAMES[p] and item["count"]==count]
            child = (root/c["folder"]).resolve()
            require(child.parent==root and data_area(child)=="归档资料（请保留）", "Unsafe or missing child")
            require(read_index(child)==[{k:v for k,v in c.items() if k!="folder"}],"Child differs from overview")
            actual.update(check(child,(a,p)))
        require(actual[(0,LIN)][0]["account"]!=actual[(1,LIN)][0]["account"],"Merged accounts")
        require(actual[(0,LIN)][0]["avatar"]!=actual[(1,LIN)][0]["avatar"],"Cross-account avatar")
        print("PASS all batch folders and overview")
        return actual
    single=data_area(root)!="data"
    require((root/("01 打开聊天记录.html" if single else "index.html")).stat().st_size>0, "No offline HTML viewer")
    chats = read_index(root)
    expected = [only] if only else list(CHATS)
    require(len(chats)==len(expected), f"Expected {len(expected)} chats, got {len(chats)}")
    require(len({c["id"] for c in chats})==len(chats), "Duplicate chat IDs")
    actual = {}
    sticker_md5, sticker_file = sticker_info()
    used_avatars = {}

    def check_avatar(item, account, person, field="avatar"):
        link = item.get(field, "")
        prefix="归档资料（请保留）/头像/" if single else "media/avatars/"
        require(re.fullmatch(prefix+r"[0-9a-f]{32}\.(?:jpg|png|gif|webp)", link),
                "Missing or malformed avatar link")
        if (account, person) not in used_avatars:
            target = inside(root,link)
            expected = path_in_backup(DEMO,base(account) + "HeadImg/" + md5(person) + ".pic")
            require(digest(target)==digest(expected), "Incorrect person or account avatar")
            used_avatars[account, person] = link
        require(used_avatars[account, person]==link, "Avatar changed for the same sender")

    # Match by synthetic message count plus name so no mapping depends on CLI sort order.
    for a,p in expected:
        original = list(messages(a,p,sticker_md5))
        matches = [c for c in chats if c["count"]==len(original) and c["name"]==NAMES[p]]
        require(len(matches)==1, f"Missing {(a,NAMES[p])}: {[(c['name'],c['count']) for c in chats]}")
        c = matches[0]
        check_avatar(c, a, p)
        check_avatar(c, a, ACCOUNTS[a], "selfAvatar")
        data = read_chat(root,c)
        actual[(a,p)] = (c,data)
        for n,(source,msg) in enumerate(zip(original,data),1):
            _,_,_,stamp,body,_,_,typ,des = source
            where = f"{a}/{NAMES[p]} #{n}"
            require(msg["t"]==stamp and msg["me"]==(des==0), f"Timestamp/direction: {where}")
            expected_kind = "other" if typ==49 and "<type>57</type>" in body else {
                1:"text",3:"image",34:"audio",43:"video",47:"sticker",49:"file"}[typ]
            require(msg["k"]==expected_kind,
                    f"Wrong message type: {where}")
            if p==GROUP and des:
                who, body = body.split(":\n",1)
                require(msg["who"]==NAMES[who], f"Missing group member at {where}: {msg['who']}")
                check_avatar(msg, a, who)
            elif msg.get("avatar"):
                check_avatar(msg, a, p if des else ACCOUNTS[a])
            if typ==1:
                require(msg["text"]==body, f"Text mismatch at {where}")

    def check_bytes(a,p,n,folder,filename,field="src"):
        msg = actual[(a,p)][1][n-1]
        key = media_key(a,p,folder,filename)
        require(msg.get(field), f"Missing {field} for {key}")
        target = inside(root,msg[field])
        require(digest(target)==digest(path_in_backup(DEMO,key)), f"Wrong attachment bytes: {key}")
        return target

    if (0,GROUP) in actual:
        c, data = actual[(0,GROUP)]
        require(data[603]['quote']['text']=="[图片]", "Quoted photo did not render")
        require(data[604]['quote']['text']==data[603]['quote']['reply'], "Nested reply did not retain the quoted title")
        require(c["chunks"]==2, "Expected 600 + 12")
        require(not data[602].get("thumb"), "Original image marked thumbnail")
        check_bytes(0,GROUP,603,"Img","603.pic_hd")
        check_bytes(0,GROUP,606,"Video","606.mp4")
        check_bytes(0,GROUP,606,"Video","606.video_thum","poster")
        sticker = data[606]
        expected_sticker=r"聊天文件/表情包/[^/]+\.gif" if single else r"media/stickers/[0-9a-f]{32}\.gif"
        require(re.fullmatch(expected_sticker,sticker.get("src","")),
                "Invalid sticker path")
        require(digest(inside(root,sticker["src"]))==digest(sticker_file),"Sticker animation changed")
        require("[捂脸]" in data[608]["text"] and "[旺柴]" in data[608]["text"],
                "Inline reactions not preserved for search")
        check_bytes(0,GROUP,608,"Audio","608.aud")
        file = check_bytes(0,GROUP,610,"OpenData","610.txt")
        require(file.read_text(encoding="utf-8")==ROUTE, "Route text mismatch")
        require(data[609].get("name")=="周末路线.txt", "File title missing")
    if (0,LIN) in actual:
        data = actual[(0,LIN)][1]
        require(data[1].get("thumb"), "Thumbnail-only message not flagged")
        check_bytes(0,LIN,2,"Img","2.pic_thum")
        for n in (3,5):
            msg = data[n-1]
            require(msg.get("missing") and all(not msg.get(k) for k in ("src","raw","poster")),
                    f"Missing media linked to wrong message/account: #{n}")
    if (1,LIN) in actual:
        check_bytes(1,LIN,2,"Img","2.pic")
        check_bytes(1,LIN,3,"Img","3.pic")
        check_bytes(1,LIN,5,"OpenData","5.txt")
    if (0,ZHOU) in actual:
        check_bytes(0,ZHOU,3,"Audio","3.aud")
        check_bytes(0,ZHOU,5,"Video","5.video_thum","poster")
        require(not actual[(0,ZHOU)][1][4].get("src"),"Poster treated as playable video")
    if not only:
        require(actual[(0,LIN)][0]["account"]!=actual[(1,LIN)][0]["account"],
                "Different accounts merged in the index")
        require(actual[(0,LIN)][0]["avatar"]!=actual[(1,LIN)][0]["avatar"],
                "Same contact ID must use its own account's avatar")
    text = "\n".join(f.read_text(encoding="utf-8-sig") for f in root.glob("*.txt"))
    require(text.strip(), "No text transcript")
    if (0,GROUP) in actual:
        require("蓝莓灯塔" in text and "海星码头" in text, "Transcript missing one of the chunks")
        require("[捂脸]" in text and "[旺柴]" in text, "Transcript lost inline reactions")
        require("<emoji " not in text and "<emoji " not in actual[(0,GROUP)][1][606]["text"],
                "Sticker markup leaked into a transcript")
    if only==(0,LIN):
        require("蓝莓灯塔" not in text and "晚霞相册" not in text, "Unselected conversation in TXT")
        require("你之前拍的两张照片" in text, "Wrong selected transcript")
        require(len(list((root/data_area(root)).rglob("*.js")))==2, "Unexpected conversation data")
        expected = set(used_avatars.values()) | {actual[(0,LIN)][1][1]["src"]}
        spaces=[root/"聊天文件",root/data_area(root)/"头像",root/data_area(root)/"视频封面"] if single else [root/"media"]
        copied = {f.relative_to(root).as_posix() for area in spaces for f in area.rglob("*") if f.is_file()}
        require(copied==expected, "Unselected attachments, avatars or stickers copied")
    print(f"PASS: {len(chats)} chats, {sum(c['count'] for c in chats)} messages — {root}")
    return actual


def run_export(out, *selection):
    out.mkdir()
    result = subprocess.run([sys.executable,"-I","-B",str(CLI),"export","--source",str(DEMO),
                             "--output",str(out),"--formats","html,txt","--avatars","--stickers",
                             "--include","text,image,audio,video,file",*selection],
                            check=True,cwd=out,stdout=subprocess.PIPE,text=True)
    summary = json.loads(result.stdout)
    if "--all" in selection:
        require((summary["messages"],summary["media"],summary["missing"])==(628,9,3),
                "Stickers or avatars changed message/attachment totals")
        require((summary["requestedChats"], summary["posterOnly"], summary["thumbnails"]) == (4, 1, 1),
                "Wrong count for selected chats, cover-only videos or thumbnails")
        require((summary["matchedStickers"], summary["stickerMissing"]) == (1, 0),
                "Sticker availability must remain distinct from media totals")
    indices = list(out.glob("*/data/index.js"))+list(out.glob("*/归档资料（请保留）/index.js"))+list(out.glob("*/汇总资料（请保留）/index.js"))
    require(len(indices)==1, "Expected exactly one top-level viewer")
    return indices[0].parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--test",action="store_true")
    modes.add_argument("--check",action="store_true")
    opt = parser.parse_args()
    fixture()
    if opt.check:
        indices = sorted([*OUT.rglob("data/index.js"),*OUT.rglob("汇总资料（请保留）/index.js")],key=lambda f:f.stat().st_mtime_ns,reverse=True)
        roots = [f.parent.parent.resolve() for f in indices]
        full = next((r for r in roots if len(read_index(r))>1),None)
        require(full,"No full export in MediaTestOutput")
        check(full)
    if opt.test:
        OUT.mkdir(exist_ok=True)
        case = Path(tempfile.mkdtemp(prefix="roundtrip-",dir=OUT))
        before = snapshot()
        try:
            all_data = check(run_export(case/"all","--all"))
            check(run_export(case/"classic","--all","--layout","classic"))
            sid = all_data[(0,LIN)][0]["id"]
            check(run_export(case/"selected","--id",sid),(0,LIN))
            check(run_export(case/"group","--id",all_data[(0,GROUP)][0]["id"]),(0,GROUP))
        finally:
            require(snapshot()==before,"The exporter modified the synthetic backup")


if __name__ == "__main__":
    main()
