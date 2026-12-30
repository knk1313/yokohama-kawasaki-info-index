import csv
import hashlib
import io
import re
import time
import urllib.error
import urllib.request
import urllib.robotparser
import zipfile
from collections import Counter
from urllib.parse import urlsplit

AGENT = "info-index-bot/0.1"
CITY_Y = "https://www.city.yokohama.lg.jp"
CITY_K = "https://www.city.kawasaki.jp"
EVENT2 = "https://cgi.city.yokohama.lg.jp/common/event2"
PREF = "https://www.pref.kanagawa.jp"

last: dict[str, float] = {}
robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


def raw(url: str) -> tuple[int, bytes]:
    host = urlsplit(url).netloc
    wait = last.get(host, 0) + 1.5 - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    last[host] = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as error:
        return error.code, b""
    except Exception as error:
        print("  error", type(error).__name__, str(error)[:120])
        return 0, b""


def allowed(url: str) -> bool:
    parts = urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in robots:
        status, body = raw(f"{root}/robots.txt")
        print(f"robots {root} {status} {len(body)}")
        parser = urllib.robotparser.RobotFileParser()
        parser.parse(body.decode("utf-8", "replace").splitlines() if status == 200 else [])
        robots[root] = parser if status == 200 or 400 <= status < 500 else None
    parser = robots[root]
    return parser is not None and parser.can_fetch(AGENT, url)


def get(url: str) -> bytes:
    if not allowed(url):
        print("NOT ALLOWED", url)
        return b""
    status, body = raw(url)
    print(f"{status} {len(body):>9} {hashlib.sha256(body).hexdigest()[:10]} {url}")
    return body


def text(body: bytes) -> str:
    for encoding in ("utf-8-sig", "cp932"):
        try:
            return body.decode(encoding)
        except UnicodeDecodeError:
            continue
    return body.decode("utf-8", "replace")


def rows(body: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text(body))))


def plain(html: str) -> str:
    html = re.sub(r"<(script|style)[\s\S]*?</\1>", "", html)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def parks() -> None:
    page = text(get(f"{PREF}/docs/b8k/cnt/f536260/index.html"))
    for link in dict.fromkeys(re.findall(r'href="([^"]+park[^"]*\.csv)"', page)):
        table = rows(get(link if link.startswith("http") else PREF + link))
        if not table:
            continue
        print("  columns", list(table[0]))
        by_city = Counter(r.get("地方公共団体名", "") for r in table)
        print("  total", len(table), by_city.most_common(40))
        for city in ("横浜市", "川崎市", "神奈川県"):
            mine = [r for r in table if city in (r.get("地方公共団体名") or "")]
            print("  ", city, len(mine), Counter(r.get("公園種別", "") for r in mine).most_common(12))
            for column in ("トイレ", "砂場", "複合遊具", "ブランコ", "すべり台", "無料駐車場", "有料駐車場"):
                print("     ", column, Counter(r.get(column, "") for r in mine).most_common(5))


def kawasaki() -> None:
    table = rows(get(f"{CITY_K}/170/cmsfiles/contents/0000116/116229/141305_public_facility.csv"))
    print("  rows", len(table), "with position", sum(bool(r.get("緯度")) for r in table))
    print("  tail", [r.get("名称") for r in table[-5:]])
    print("  library", [r["名称"] for r in table if "図書館" in (r.get("名称") or "")][:20])
    body = get("https://eventapp.city.kawasaki.jp/data/api/v1/events?from=2027-01-01&to=2027-01-31&page=1")
    print("  events", re.findall(rb'"total_numbers":(\d+)', body)[:1])
    get(f"{CITY_K}/main/event2/next.html")
    get(f"{CITY_K}/kodomo/category/272-12-0-0-0-0-0-0-0-0.html")


def xlsx_head(body: bytes) -> None:
    if not body.startswith(b"PK"):
        return
    with zipfile.ZipFile(io.BytesIO(body)) as book:
        shared = []
        if "xl/sharedStrings.xml" in book.namelist():
            xml = book.read("xl/sharedStrings.xml").decode()
            shared = [re.sub(r"<[^>]+>", "", s) for s in re.findall(r"<si>([\s\S]*?)</si>", xml)]
        for name in [n for n in book.namelist() if n.startswith("xl/worksheets/sheet")][:3]:
            sheet = book.read(name).decode()
            lines = re.findall(r"<row [\s\S]*?</row>", sheet)
            print("  ", name, "rows", len(lines))
            for line in lines[:4]:
                cells = re.findall(r'<c [^>]*?(?:t="(\w+)")?[^>]*?>(?:[\s\S]*?<v>([^<]*)</v>)?', line)
                print("    ", [shared[int(v)] if t == "s" and v else v for t, v in cells][:24])


def yokohama() -> None:
    table = text(get(f"{CITY_Y}/city-info/zaisei/fmsuishin/facility-management/hakusyo/manejiment_hakusho.files/0058_20260408.csv"))
    print("  lines", table.count("\n"))
    xlsx_head(get(f"{CITY_Y}/kurashi/machizukuri-kankyo/midori-koen/koen/kouen.files/R8kouenitirann.xlsx"))
    get(f"{CITY_Y}/kohoku/event-bosyu/calendar/list_calendar202701.html")
    listing = f"{EVENT2}/event_list.html?txt=&canparticipate=&railway_id=&term_after=2027-01-04&term_before=2027-01-31&term_is_application=0&selectiongroups=&num=20&pos=0"
    first, second = get(listing), get(listing)
    print("  same body twice", first == second, re.findall(r"(\d+)\s*件", plain(text(first)))[:3])


PERIOD_IDS = "109405 88528 109806 108839 107797 86711 103889 108841 73408 93620 109402 110816 110507 108263 111474 111350 111479 111357 111584 110950 111860 108656 108471 111941 103768 111768 103772 111948 112211 112396 111770 111564 111950 112511 111761 112240 112102 112046 103775 112121 103766 111984".split()


def period_events() -> None:
    for event in PERIOD_IDS:
        page = plain(text(get(f"{EVENT2}/event_detail.html?id={event}")))
        ics = text(get(f"{EVENT2}/event/{event}/event.ics"))
        days = sorted({d[:8] for d in re.findall(r"DTSTART[^:\n]*:(\d{8}T?\d*)", ics)})
        when = re.search(r"日程\s.{0,260}", page)
        print("   ", event, "ics", ics.count("BEGIN:VEVENT"), days[:12], "rrule", "RRULE" in ics)
        print("     ", when[0] if when else page[:200])


for job in (kawasaki, yokohama, parks, period_events):
    print(f"== {job.__name__}")
    job()
