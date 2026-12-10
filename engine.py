"""Desktop collection engine. Uses ordinary browser navigation, not direct API calls."""
import csv
import json
import re
from pathlib import Path
from time import monotonic
from urllib.parse import quote, urlsplit
from collections import OrderedDict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

FIELDS = OrderedDict([
    ("name","Название компании"), ("category","Вид деятельности"),
    ("city","Город"), ("address","Адрес"), ("phones","Телефон"),
    ("emails","Email"), ("websites","Сайт"), ("socials","Соцсети"),
    ("source","Источник"), ("url","Ссылка на карточку")
])
LIST_FIELDS = ("phones","emails","websites","socials")
BLOCK = re.compile(r"подтвердите, что вы не робот|введите символы с картинки|слишком много запросов|проверка безопасности", re.I)
PHONE = re.compile(r"(?:\+7|8)[\s\-‒–—()]*\d{3}[\s\-‒–—()]*\d{3}[\s\-‒–—()]*\d{2}[\s\-‒–—()]*\d{2}")
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
class Restricted(Exception): pass
class Cancelled(Exception): pass

def unique(seq):
    return list(dict.fromkeys(x for x in seq if x))

def phone(s):
    d=re.sub(r"\D","",s)
    return "+7"+d[1:] if len(d)==11 and d[0] in "78" else ""

def norm(s):
    return re.sub(r"[\W_]+","",s.lower().replace("ё","е"))

def check(page, stop):
    if stop.is_set(): raise Cancelled()
    if BLOCK.search(page.locator("body").inner_text(timeout=5000)[:2000]):
        raise Restricted("Источник ограничил доступ. Поиск остановлен.")

def navigate(page,url,stop):
    if stop.is_set(): raise Cancelled()
    r=page.goto(url,wait_until="domcontentloaded",timeout=30000)
    if r and r.status in (403,429): raise Restricted("Источник ограничил доступ.")
    check(page,stop)

def contact_block(text,source):
    lines=[x.strip() for x in text.replace("\u200b","\n").splitlines()]
    if "Контакты" not in lines: return ""
    start=lines.index("Контакты")+1
    end={"Похожие организации","Товары и услуги","Компания следит за актуальностью данных","Время работы"}
    out=[]
    for line in lines[start:]:
        if line in end: break
        out.append(line)
    return "\n".join(out)

def blank(item,city,category):
    return dict(name=item["name"],category=category,city=city,address=item.get("address",""),
                phones=[],emails=[],websites=[],socials=[],source=item["source"],url=item["url"])

def website(value):
    value=value.strip()
    if not value.startswith(("https://","http://")): value="https://"+value
    p=urlsplit(value)
    if not p.hostname or "." not in p.hostname or p.username or p.password: return ""
    return value

def social(value):
    p=urlsplit(value)
    h=(p.hostname or "").removeprefix("www.")
    if h not in {"vk.ru","vk.com","t.me","telegram.me","youtube.com","ok.ru"}: return ""
    path=p.path.rstrip("/")
    if not path or re.fullmatch(r"/(?:id|\+)?\d+",path): return ""
    if path.lower() in {"/yandex.maps","/mapsyandex"}: return ""
    return "https://"+h+path

def from_dom(page,item,city,category,stop,opened=False):
    if not opened: navigate(page,item["url"],stop)
    deadline=monotonic()+3
    block=""
    while monotonic()<deadline:
        check(page,stop)
        block=contact_block(page.locator("body").inner_text(timeout=5000),item["source"])
        if PHONE.search(block) or "Показать телефон" in block or "Показать номер" in block: break
        page.wait_for_timeout(150)
    buttons=page.get_by_text(re.compile(r"^(Показать телефон|Показать номер|Показать телефоны)$",re.I))
    for b in buttons.all():
        if b.is_visible():
            try: b.click(timeout=1000); page.wait_for_timeout(350)
            except Exception: pass
            break
    check(page,stop)
    block=contact_block(page.locator("body").inner_text(timeout=5000),item["source"])
    r=blank(item,city,category)
    r["phones"]=unique(phone(x) for x in PHONE.findall(block))
    r["emails"]=unique(EMAIL.findall(block))
    for line in block.splitlines():
        if re.fullmatch(r"(?:https?://)?[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^ ]*)?",line):
            r["websites"].append(website(line))
        if not r["address"] and re.search(r"улица|ул\.|проспект|шоссе|переулок|бульвар|проезд",line,re.I) and re.search(r"\d",line):
            r["address"]=line
    r["websites"]=unique(r["websites"])
    # Only social links inside a contact-specific DOM container when present.
    # Otherwise leave blank rather than exporting unrelated page links.
    for a in page.locator('[class*="business-contacts"] a[href], [class*="orgpage-contacts"] a[href]').evaluate_all("els=>els.map(e=>e.href)"):
        r["socials"].append(social(a))
    for line in block.splitlines():
        if re.fullmatch(r"(?:https?://)?(?:www\.)?(?:vk\.(?:ru|com)|t\.me|telegram\.me|youtube\.com|ok\.ru)/[^\s]+",line,re.I):
            r["socials"].append(social(website(line)))
    r["socials"]=unique(r["socials"])
    return r

def gis_links(page):
    raw=page.locator('a[href*="/firm/"]').evaluate_all("els=>els.map(e=>({name:(e.innerText||'').trim(),url:e.href}))")
    out={}
    for x in raw:
        p=urlsplit(x["url"])
        m=re.search(r"/firm/(\d+)",p.path)
        if p.hostname not in ("2gis.ru","www.2gis.ru") or not m or not x["name"]: continue
        out.setdefault(m[1],dict(id=m[1],name=x["name"],url=f"https://2gis.ru/{p.path.split(chr(47))[1]}/firm/{m[1]}",source="2ГИС"))
    return list(out.values())

def gis_search_url(slug, category, rubric_id=None):
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
        raise ValueError("Некорректный код города")
    url=f"https://2gis.ru/{slug}/search/{quote(category,safe='')}"
    if rubric_id and str(rubric_id).isdigit():
        url += f"/rubricId/{rubric_id}"
    return url + "/filters/sort=name"


def collect_gis(page,city,slug,category,stop,log,cap=None,rubric_id=None):
    # Discover and process one result page at a time; stop when the caller's
    # final quota is reached. Only follow actual visible pagination links.
    url=gis_search_url(slug,category,rubric_id)
    seen=set();visited=set();page_no=1
    while url and url not in visited:
        visited.add(url);navigate(page,url,stop)
        page.locator('a[href*="/firm/"]').first.wait_for(timeout=15000)
        check(page,stop)
        items=[r for r in gis_links(page) if r["id"] not in seen]
        if not items:break
        next_url=None;n=page_no+1
        links=page.locator('a[href*="/page/"]').evaluate_all("""els=>els.filter(e=>e.getClientRects().length).map(e=>({text:(e.innerText||'').trim(),url:e.href}))""")
        for link in links:
            parsed=urlsplit(link['url'])
            if parsed.hostname in ('2gis.ru','www.2gis.ru') and parsed.scheme=='https' and '/search/' in parsed.path and re.search(rf'/page/{n}(?:/|$)',parsed.path) and link['text']==str(n):
                next_url=link['url'];break
        log(f"2ГИС: страница {page_no}, новых {len(items)}")
        for item in items:
            check(page,stop)
            if cap and len(seen)>=cap:return
            seen.add(item['id'])
            try:yield from_dom(page,item,city,category,stop)
            except (Restricted,Cancelled):raise
            except Exception as e:log(f"2ГИС: карточка {item['name']} не прочитана ({type(e).__name__})")
        url=next_url;page_no=n
    log(f"2ГИС: доступные страницы завершены, карточек {len(seen)}")


def yandex_links(page):
    rows=page.locator(".search-snippet-view").evaluate_all("""els=>els.map(c=>({name:c.querySelector('.search-business-snippet-view__title')?.innerText.trim()||'',address:c.querySelector('.search-business-snippet-view__address')?.innerText.trim()||'',url:c.querySelector('a[href*="/org/"]')?.href||''}))""")
    out={}
    for r in rows:
        p=urlsplit(r["url"])
        m=re.search(r"/org/(?:[^/]+/)?(\d+)(?:/|$)",p.path)
        if p.hostname not in ("yandex.ru","www.yandex.ru") or not m or not r["name"]:continue
        r["url"]="https://"+p.hostname+p.path
        r["source"]="Яндекс Карты"; out[m[1]]=r
    return list(out.values())

def collect_yandex(page,city,category,stop,log,cap=None):
    navigate(page,"https://yandex.ru/maps/?mode=search&text="+quote(category+" "+city,safe=""),stop)
    page.locator(".search-snippet-view").first.wait_for(timeout=15000)
    records={};stale=0
    for _ in range(120):
        check(page,stop); before=len(records)
        for r in yandex_links(page): records[r["url"]]=r
        if cap and len(records)>=cap: break
        stale=stale+1 if len(records)==before else 0
        if stale>=4:break
        page.locator(".search-snippet-view").evaluate_all("""els=>{if(!els.length)return; let p=els[0].parentElement;while(p){if(/auto|scroll/.test(getComputedStyle(p).overflowY)&&p.scrollHeight>p.clientHeight+10){p.scrollTop+=Math.max(350,p.clientHeight*.85);return;}p=p.parentElement;}}""")
        page.wait_for_timeout(800)
    log(f"Яндекс: найдено карточек {len(records)}")
    for item in records.values():
        check(page,stop)
        try:yield from_dom(page,item,city,category,stop)
        except (Restricted,Cancelled):raise
        except Exception as e:log(f"Яндекс: карточка {item['name']} не прочитана ({type(e).__name__})")

def norm_address(s,city):
    s=re.sub(r"\b(?:улица|ул\.|проспект|просп\.|пр-т)(?=\s|$)\s*", "", s.lower())
    return norm(s.replace(city.lower(),""))

def merge(records,r,dedup):
    if dedup:
        for old in records:
            a,b=norm_address(old["address"],old["city"]),norm_address(r["address"],r["city"])
            if old["url"]==r["url"] or (a and a==b and norm(old["name"])==norm(r["name"]) and norm(old["city"])==norm(r["city"])):
                for k in LIST_FIELDS:old[k]=unique(old[k]+r[k])
                old["source"]=", ".join(unique(old["source"].split(", ")+r["source"].split(", ")))
                return
    records.append(r)

def export(records,fields,path,options=None):
    options=options or {};fields=list(fields)
    if options.get("empty"):
        fields=[k for k in fields if any(r.get(k) for r in records)] or list(fields)
    if str(path).lower().endswith(".json"):
        Path(path).write_text(json.dumps([{k:r.get(k,"") for k in fields} for r in records],ensure_ascii=False,indent=2),encoding="utf-8");return
    columns=[]
    for k in fields:
        if k=="phones" and options.get("split"):
            count=max(1,max((len(r.get(k,[])) for r in records),default=0))
            columns.extend((k,i,f"Телефон {i+1}") for i in range(count))
        else:columns.append((k,None,FIELDS[k]))
    def val(r,k,i):
        v=r.get(k,"")
        if i is not None:return v[i] if isinstance(v,list) and i<len(v) else ""
        return "; ".join(v) if isinstance(v,list) else str(v)
    headers=[c[2] for c in columns]
    if str(path).lower().endswith(".csv"):
        with open(path,"w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f,delimiter=";");w.writerow(headers)
            for r in records:
                row=[val(r,k,i) for k,i,_ in columns]
                w.writerow(["'"+x if x.startswith(("=","+","-","@")) else x for x in row])
    else:
        wb=Workbook();ws=wb.active;ws.title="Организации";ws.append(headers)
        for c in ws[1]:c.font=Font(color="FFFFFF",bold=True);c.fill=PatternFill("solid",fgColor="4564F5")
        for r in records:
            ws.append([val(r,k,i) for k,i,_ in columns])
            for c in ws[ws.max_row]:c.data_type="s"
        for c in ws[1]:ws.column_dimensions[c.column_letter].width=32
        ws.freeze_panes="A2";ws.auto_filter.ref=ws.dimensions;wb.save(path)
