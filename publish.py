"""Generate the public link index. No article bodies or image files are stored."""
import concurrent.futures
import datetime as dt
import email.utils
import hashlib
import html
import json
from pathlib import Path
import re
import urllib.parse as urls
import urllib.request
from xml.etree import ElementTree as ET

ZONE = dt.timezone(dt.timedelta(hours=8))
SOURCES = [
    ("https://design-milk.com/category/interior-design/feed/", "room"),
    ("https://design-milk.com/category/architecture/feed/", "arch"),
    ("https://www.dezeen.com/interiors/feed/", "room"),
    ("https://www.dezeen.com/tag/set-design/feed/", "stage"),
    ("https://www.dezeen.com/tag/exhibition-design/feed/", "stage"),
    ("https://www.dezeen.com/architecture/feed/", "arch"),
    ("https://design-milk.com/tag/installation/feed/", "stage"),
    ("https://dashboard.gooood.cn/feed", "more"),
]
LIMIT = {"room":5, "arch":4, "stage":4, "more":3}
LENSES = [
    ("展线与观众", r"exhibition|installation|display", "观察展品之间的空处。假如两个人逆向经过，在哪里会主动让路？", "在两个展品之间添一道矮墙，画出新的观看顺序。"),
    ("从街面到餐桌", r"restaurant|café|bistro|pizza|dining", "观察入口、点餐与落座的三处边界。什么让人放慢脚步，什么让人继续前行？", "画出客人和服务员两条路线，找出交叉点。"),
    ("光怎样改变尺度", r"light|illumination|shadow|window|glass", "把照片转为灰阶。最亮的部分在空间尽头，还是在触手可及的桌面？沿着亮暗交界寻找空间的深度。", "给同一张草图画两种光源位置，比较哪一版显得更宽。"),
    ("台前与幕后", r"stage|film|set design|opera|concert", "先找出镜头外的空间线索。门洞、被切掉的墙面和暗场，分别暗示了怎样的环境？", "把场景拆成三层纸景，前景左右移动两次，各拍一张照片。"),
    ("日常的边界", r"apartment|house|residence|住宅|公寓", "想象访客站在门口，判断哪些生活痕迹一眼可见。对照另一座住宅，比较它们处理私密性的方式。", "用一张纸遮住图中一个开口，观察视线的终点如何变化。"),
    ("材料的相遇", r".", "在两件作品里各找一处材料接缝。留缝、压边和转角会让你对材料的厚度产生什么判断？", "取两张不同质感的纸，分别试一次搭接与平接。"),
]

def period(t):
    local = t.astimezone(ZONE)
    sunday = local.date() + dt.timedelta(days=6-local.weekday())
    if local.weekday()==6 and local.hour>=18 and local.time()>dt.time(18):
        sunday += dt.timedelta(days=7)
    return sunday.isoformat()

SPECIALS = {
    "2026-12-20": ("一条街，一张桌，两种相遇", "Nîmes", "从尼姆会议中心穿过建筑的街道，看到多伦多办公室里的长桌。前者把人引向不同出口，后者把人留在同一条边上。试着在图中找出能停下来交谈又不挡路的地方。", "画出一条直通出口的路，加一张桌子。把它摆成顺着路和横着路两种方式，判断哪种更容易停下来聊两句。"),
    "2026-12-13": ("小店里，什么让你记得住", "Oscuro Ramen", "把墨西哥城的拉面店与哥本哈根的餐饮空间放在一起。先忽略招牌，找出反复出现的线条和材质。等看完第二个项目，再回忆第一个空间里最容易描述的细节。", "各用三个色块和一条线画出两家店，把品牌文字藏起来让朋友辨认。"),
    "2026-12-06": ("镜面把房间借给了谁", "Café Ballet", "一面镜子能延长空间，也能把本来分开的两桌客人放在同一个视野里。观察 Café Ballet 的镜面和屏幕，试着分辨远处的亮斑来自灯、影像还是反射。", "画两条视线，一条从门口出发，另一条从座位出发，找出镜中会出现什么。"),
}

def heading(entries, day):
    if day in SPECIALS:
        title, cue, guide, task = SPECIALS[day]
        cover=next((x for x in entries if cue in x["title"]),None)
        if cover:
            entries.insert(0,entries.pop(entries.index(cover)))
            return {"title":title,"guide":guide,"task":task}
    a = entries[0]
    for title, pattern, guide, task in LENSES:
        if re.search(pattern, a["title"]+" "+a["tags"], re.I):
            second=next((x for x in entries[1:] if x["area"]!=a["area"]),entries[1])
            compare={"stage":"看舞台与展陈时，想象撤去主要道具后还剩下哪些方向提示。","room":"看室内项目时，把视点降低到坐姿高度，再判断空间边界。","arch":"看建筑项目时，退到街对面，比较远近两个尺度下的入口。","more":"观察一处做工，想象它被放大到建筑尺度的样子。"}
            other=second["title"]
            return {"title": title, "guide": guide+" 对照本期的《"+other+"》。"+compare[second["area"]],"task":task}

def select(group):
    def rank(x):
        penalty = 7 if re.search(r"roundup|best .*of|week in|awards|most.read|top [0-9]+|Friday Five|^Eight |^Who is|advertorial",x["title"],re.I) else 0
        return (penalty-min(len(x["images"]), 9), -x["at"], x["id"])
    ordered = sorted(group, key=rank)
    picked = [x for cat,limit in LIMIT.items() for x in [y for y in ordered if y["area"]==cat][:limit]]
    return sorted(picked,key=rank)

def merge(index, items, now):
    issues = index["issues"]
    pool = {v["id"]:v for v in index["upcoming"]}
    seen = {x["id"] for edition in issues.values() for x in edition["entries"]}
    for item in items:
        if item["id"] not in seen:
            pool.setdefault(item["id"],item)
    grouped = {}
    for item in pool.values():
        day = period(dt.datetime.fromtimestamp(item["at"]/1000, ZONE))
        grouped.setdefault(day,[]).append(item)
    pending = []
    for day, group in sorted(grouped.items()):
        closing = dt.datetime.fromisoformat(day+"T18:00:00+08:00")
        if day in issues:
            continue
        if closing>now:
            pending.extend(group)
            continue
        if len(group)<2:
            continue
        entries = select(group)
        text=heading(entries,day)
        if any(ed["title"]==text["title"] for ed in issues.values()):
            text["title"]+=" · "+entries[0]["title"]
        issues[day] = {**text,"entries":entries,"backfill":(now-closing).days>=1}
    index["upcoming"] = sorted(pending,key=lambda x:x["id"])
    return index

def clean(text, n):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ",text or "")).split())[:n]

def picture(url):
    u=urls.urlsplit(url)
    return u.scheme=="https" and not u.query and not u.fragment and (
        (u.netloc=="design-milk.com" and u.path.startswith("/images/")) or
        (re.fullmatch(r"static(-\d{4})?\.dezeen\.com",u.netloc) and u.path.startswith("/uploads/")))

def parse(i, data):
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper() or len(data)>5500000:
        raise ValueError("invalid XML")
    rows=[]
    for item in ET.fromstring(data).findall("./channel/item"):
        link=(item.findtext("link") or "").strip().split("?")[0].split("#")[0].rstrip("/")
        if not re.fullmatch(r"https://(?:www\.dezeen\.com|design-milk\.com|www\.gooood\.cn)/[^\s?#]+",link):
            continue
        try:
            when=email.utils.parsedate_to_datetime(item.findtext("pubDate")).timestamp()
        except (TypeError,ValueError):
            continue
        title=clean(item.findtext("title"),180)
        if not title or when>dt.datetime.now(ZONE).timestamp()+86400:
            continue
        tags=" · ".join(clean(t.text,50) for t in item.findall("category")[:12])
        area=SOURCES[i][1]
        if i==7:
            area="room" if "室内" in tags else "arch" if "建筑" in tags else "more"
        if re.search("set and stage design|exhibition design|film sets",tags,re.I):
            area="stage"
        content=item.findtext("{*}encoded") or ""
        pictures=re.findall(r'''(?i)<img\b[^>]{0,5000}?\ssrc\s*=\s*["'](https://[^"'\s<>]{1,1024})["']''',content)
        links=list(dict.fromkeys(p for p in pictures if picture(p)))
        large=[p for p in links if not re.search(r"-(?:[12]?\d\d|3\d\d)x(?:[12]?\d\d|3\d\d)\.",p)]
        links=(large or links)[:16]
        rows.append(dict(id="net-"+hashlib.sha256(link.encode()).hexdigest()[:24],source=i,area=area,
                         title=title,at=int(when*1000),link=link,tags=tags,images=links))
    return rows

class LocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urls.urlsplit(newurl)
        if u.scheme!="https" or u.netloc!=urls.urlsplit(req.full_url).netloc:
            raise ValueError("unexpected redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def fetch(i):
    try:
        req=urllib.request.Request(SOURCES[i][0],headers={"User-Agent":"Guanwu/2.0 RSS Reader"})
        with urllib.request.build_opener(LocalRedirect()).open(req,timeout=18) as r:
            return parse(i,r.read(5500001))
    except Exception as e:
        print("feed",i,type(e).__name__)
        return []

def main():
    path=Path("index.json")
    index=json.loads(path.read_text()) if path.exists() else dict(schema=1,issues={},upcoming=[])
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        groups=list(pool.map(fetch,range(len(SOURCES))))
    print("feed sizes",[len(x) for x in groups])
    if sum(bool(g) for g in groups)<4:
        raise SystemExit("Not enough live sources. Keep the previous edition.")
    merge(index,[item for g in groups for item in g],dt.datetime.now(ZONE))
    result=json.dumps(index,ensure_ascii=False,indent=1,sort_keys=True)+"\n"
    path.with_suffix(".tmp").write_text(result)
    path.with_suffix(".tmp").replace(path)
    print("issues",len(index["issues"]),"latest",max(index["issues"],default="-"))

if __name__=="__main__":
    main()
