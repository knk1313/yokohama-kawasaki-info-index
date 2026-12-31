import json
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Any

from info_pipeline.adapters.base import ExtractContext, SourceSpec
from info_pipeline.adapters.standard_facilities import (
    PARK_CODE,
    PARK_NAME,
    CategoryRules,
    Position,
    Row,
    as_json,
    category_of,
    cell,
    file_on,
    positions,
    read_table,
    web_page,
)
from info_pipeline.adapters.standard_hours import LONGEST_ASIDE, WEEK, hours_and_closed
from info_pipeline.clock import japan_today
from info_pipeline.event_categories import NOT_AN_EVENT
from info_pipeline.event_status import status_in_title, without_status
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.municipalities import HERE
from info_pipeline.records import EventRecord, Occurrence, PlaceRecord, Record
from info_pipeline.texts import (
    CONTACT,
    NOT_LISTED,
    PREFECTURE,
    clean_address,
    event_name,
    fee_of,
    nfkc,
    one_line,
    tidy_hours,
    tidy_text,
)

Facts = dict[str, Any]
Reader = Callable[[Sequence[Row], str | None, date], list[Facts]]

CC_BY = "CC BY 4.0"
OTHER_LABELS = {
    "所在地_連結表記": ("所在地_連結標記", "所在地_連結表示", "住所"),
    "利用可能時間特記事項": ("利用可能日時特記事項",),
    "方書": ("建物名等（方書）",),
    "地方公共団体名": ("市区町村名",),
}
PLACE_NEEDS = ("名称", "所在地_連結表記")
EVENT_NEEDS = ("イベント名", "開始日", "所在地_連結表記")

NOT_TO_VISIT = (
    "学校|幼稚園|保育|こども園|学童|児童クラブ|児童館|病院|診療所|消防|火葬|斎場|霊園|墓園|墓地|処理|下水|浄水|ポンプ場|給食|(?<!総合)自治会|町内会|"
    "(?:役所|役場|支所|出張所|事務所|駐車場|駐輪場|トイレ|倉庫|住宅|集会所|サービスセンター)$"
)
FACILITY_CATEGORIES: CategoryRules = (
    (None, NOT_TO_VISIT),
    ("other", "公文書館"),
    ("library", "図書館|図書室|図書センター"),
    (
        "museum",
        "美術館|博物館|資料館|科学館|記念館|文学館|歴史館|郷土館|民俗館|平和館|民家園|ミュージアム|プラネタリウム|ギャラリー",
    ),
    ("leisure", "動物園|水族館|植物園|キャンプ場|遊園地"),
    ("tourist", "道の駅|観光案内所|観光交流"),
    (
        "sports",
        "体育館|アリーナ|スポーツセンター|武道館|弓道場|プール|グラウンド|グランド|余熱利用|運動場|球場|テニスコート|競技場|体育センター",
    ),
    (
        "culture",
        "ホール|劇場|能楽堂|音楽堂|芸術|アートセンター|(?<!教育)文化会館|文化(?:総合)?センター|国際交流センター",
    ),
    ("park", PARK_NAME.pattern),
    (
        "community-center",
        "公民館|市民館|区民館|会館|コミュニティ|コミセン|市民センター|区民センター|町民センター|地区センター|地域センター|"
        "交流センター|交流館|交流プラザ|市民プラザ|生涯学習|市民活動|男女共同参画|男女平等|福祉センター",
    ),
)
SPOTS = frozenset({"park", "museum", "tourist", "viewpoint", "leisure", "nature"})
DROP_IN = (
    "児童館|児童センター|子育て支援センター|子育て支援拠点|つどいの?広場|子育て(?:ひろば|広場)|親子(?:ひろば|広場)"
)
ENROLLED = "保育|幼稚園|こども園|学童|児童クラブ|ナーサリー|病児"

_LABELLED_CLOSED = re.compile(r"【?(?:休[館園所室業場]日|定休日|閉[館鎖所]日)(?:】\s*[:：]?|\s*[:：])\s*")
_LABELLED_HOURS = re.compile(r"【(?P<label>[^】]*時間[^】]*)】\s*(?P<said>.*)")
_USUAL_HOURS = re.compile("(?:(?:ご?利用(?:可能)?|開館|開園|開所|開場|営業|供用)時間)(?P<and_more>.*)")
_A_SPAN = re.compile(r"\d{1,2}(?::\d{2}|時)[^\d、。]{0,4}[~〜-]")
_A_CLOCK = re.compile(r"\d{1,2}(?::\d{2}|時)")
_A_WARD = re.compile(r"[^\d\s市]{1,4}?区(?!画)")
_ANOTHER_PLACE = re.compile(
    r"東京[都]|北海[道]|(?:京都|大阪)府|[^\d\s]{2,3}県|[^\d\s]{1,5}?市(?![場\d])|[^\d\s]{1,4}?区(?!画)|[^\d\s]{1,5}?郡(?=.{1,5}[町村])"
)
_CONTACT = re.compile(rf"{CONTACT.pattern}|(?<![\d,.])0\d{{1,4}} \d{{1,4}} \d{{3,4}}(?!\d)")
_FROM_A_CONTACT = re.compile(
    rf"[\s(,、/・:;。]*(?:(?:TEL|FAX|電話(?:番号)?|ファクス|☎|(?:お?問い?合わ?せ|申し?込み?|連絡)先?)[\s:・]*)*(?:{_CONTACT.pattern}).*",
    re.IGNORECASE | re.DOTALL,
)
_A_NUMBER_MADE_A_DATE = re.compile(r"\d+月\d+日|[A-Z][a-z]{2}-\d+|\d+-[A-Z][a-z]{2}")

_ERAS = {"令和": 2018, "R": 2018, "平成": 1988, "H": 1988}
_DATE = re.compile(
    r"(?:(?P<era>令和|平成|R|H)(?P<of_era>元|\d{1,2})|(?P<year>\d{4}))[-/.年](?P<month>\d{1,2})[-/.月](?P<day>\d{1,2})日?"
    r"|(?P<plain>\d{8})"
)
_AFTER_A_DATE = re.compile(r"\s*(?:\([月火水木金土日](?:・?祝)?\))?(?:[T\s]*0?0:00(?::00)?(?:\.0+)?)?")
_DATE_AT_HEAD = re.compile(r"^【\d{1,2}[/月]\d{1,2}日?(?:[（(][月火水木金土日祝・]+[）)])?(?:開催)?】\s*")
_EVERY_DAY = re.compile("毎日|連日")
_BUT_NOT = re.compile("休|除|以外|のみ|ただし|但し|受付|申込|予約")
_ONLINE = re.compile("オンライン|Zoom|YouTube|ウェビナー|Web(?:開催|配信)|ウェブ(?:開催|配信)", re.IGNORECASE)
_HALF_AFTER = re.compile(r"(\d{1,2}(?::\d{2}){0,2})\s*([AP])\.?M\b\.?", re.IGNORECASE)
_HALF_BEFORE = re.compile(r"\b([AP])\.?M\.?\s*(?=\d)", re.IGNORECASE)
_HALVES = {"A": "午前", "P": "午後"}
_DAYS_IN_A_ROW = re.compile(rf"([{WEEK}])(?:曜日?)?\s*(?:[~〜\-‐–—ー]|から)\s*([{WEEK}])")
_ANY_DAY = re.compile("毎日|全日|全曜日|年中無休|無休")
_YES = re.compile("有|あり|1|○|〇|オンライン.*")


def without_contact(text: str | None) -> str | None:
    return None if text is None or _CONTACT.search(nfkc(text)) else text


def _before_a_contact(text: str) -> str:
    return _FROM_A_CONTACT.sub("", nfkc(text)) if _CONTACT.search(nfkc(text)) else text


def _on_a_24_hour_clock(text: str) -> str:
    plain = _HALF_AFTER.sub(lambda said: f"{_HALVES[said[2].upper()]}{said[1]}", nfkc(text))
    return _HALF_BEFORE.sub(lambda said: _HALVES[said[1].upper()], plain)


def _standard(row: Row) -> Row:
    return {**row, **{name: cell(row, name, *others) for name, others in OTHER_LABELS.items()}}


def _table(body: bytes, needs: Sequence[str]) -> list[Row]:
    rows = read_table(body, [name for name in needs if name not in OTHER_LABELS])
    for name in needs:
        labels = (name, *OTHER_LABELS.get(name, ()))
        if not any(label in row for row in rows for label in labels):
            raise LookupError(f"CSVに要る列が見つからない: {name}（{'、'.join(labels[1:])}）")
    return [_standard(row) for row in rows]


def _written_address(row: Row) -> str:
    return _before_a_contact(_joined_address(row))


def _joined_address(row: Row) -> str:
    if whole := cell(row, "所在地_連結表記"):
        return whole
    number = cell(row, "所在地_番地以下")
    parts = (cell(row, "所在地_市区町村"), cell(row, "所在地_町字"))
    return "".join([*parts, "" if _A_NUMBER_MADE_A_DATE.fullmatch(nfkc(number)) else number]) if parts[1] else ""


def _placed(row: Row, city: str | None) -> tuple[str | None, str | None]:
    written = re.sub(r"^〒?\d{3}-\d{4}\s*", "", one_line(nfkc(_written_address(row))))
    address = written.removeprefix(PREFECTURE).strip()
    if area := HERE.area_of(address):
        return clean_address(address), area
    said = nfkc(cell(row, "所在地_市区町村"))
    town = said or city or nfkc(cell(row, "地方公共団体名")).removeprefix(PREFECTURE)
    if _A_WARD.match(address):
        town = re.sub(r"(?<=市)[^市]+区$", "", town)
    area = HERE.area_of(f"{town}{address}") if town else None
    in_a_ward = any(area in wards.values() for wards in HERE.wards.values()) and not HERE.ward_in(town)
    if area is None or (_ANOTHER_PLACE.match(address) and not in_a_ward):
        return None, None
    return clean_address(f"{town}{address}") if address else None, area


def _lot(row: Row) -> str:
    address = clean_address(_written_address(row))
    numbered = re.match(r"\D*\d[\d-]*", address)
    return numbered[0] if numbered else address


def _points(rows: Sequence[Row]) -> list[Position]:
    return positions([{**row, "所在地_連結表記": _lot(row)} for row in rows])


def _with_building(address: str, building: str) -> str:
    plain = without_contact(tidy_text(building))
    return f"{address} {plain}" if plain and plain not in address else address


def _open_days(text: str) -> str:
    plain = _ANY_DAY.sub(WEEK, nfkc(text).replace("平日", "月火水木金"))
    plain = _DAYS_IN_A_ROW.sub(lambda said: _from_day_to_day(said[1], said[2]), plain)
    return re.sub(r"曜日?|祝日?|[・、,，/\s]", "", plain)


def _from_day_to_day(first: str, last: str) -> str:
    row = (WEEK + WEEK)[WEEK.index(first) :]
    return row[: row.index(last, 1 if first == last else 0) + 1]


def _hours_with_exceptions(said: str) -> tuple[str, list[str]]:
    exceptions = [inside for inside in re.findall(r"\(([^()]*)\)", said) if _A_CLOCK.search(inside)]
    plain = re.sub(r"\(([^()]*)\)", lambda found: "" if found[1] in exceptions else found[0], said)
    parts = [part for part in re.split("[、。]", plain) if part.strip()]
    spans = [part for part in parts if _A_SPAN.search(part) or not _A_CLOCK.search(part)]
    exceptions += [part for part in parts if part not in spans]
    return "、".join(spans), exceptions


def _notes(text: str) -> tuple[str, list[str]]:
    about, asides = [], []
    for line in re.split(r"\n|(?=【)", nfkc(text)):
        said = "".join(without_contact(sentence) or "" for sentence in re.split("(?<=。)", line)).strip()
        labelled = _LABELLED_HOURS.fullmatch(said)
        if labelled is None:
            about.append(_LABELLED_CLOSED.sub("休館日は", said))
            continue
        usual = _USUAL_HOURS.fullmatch(labelled["label"])
        if usual and not usual["and_more"] and "料" not in labelled["said"] and _A_SPAN.search(labelled["said"]):
            spans, exceptions = _hours_with_exceptions(labelled["said"])
            about.append(f"利用可能時間は{spans}")
            asides += [tidy_text(exception) for exception in exceptions]
        elif plain := tidy_text(labelled["said"]).rstrip("。"):
            asides.append(plain if usual else f"{labelled['label']}は{plain}")
    return "\n".join(about), [aside for aside in asides if aside]


def _with_asides(hours: str | None, asides: Sequence[str]) -> str | None:
    said = "。".join(asides)
    if not hours or not said:
        return hours
    if len(said) > LONGEST_ASIDE:
        return None
    return f"{hours[:-1]}。{said}）" if hours.endswith("）") else f"{hours}（{said}）"


def _hours(row: Row) -> tuple[str | None, str | None]:
    days = _open_days(cell(row, "利用可能曜日"))
    clocks = {name: tidy_hours(_on_a_24_hour_clock(cell(row, name))) or "" for name in ("開始時間", "終了時間")}
    note, asides = _notes(cell(row, "利用可能時間特記事項"))
    hours, closed = hours_and_closed({**row, **clocks, "利用可能曜日": days, "利用可能時間特記事項": note})
    read = set(days) <= set(WEEK)
    if not read and (said := without_contact(tidy_text(cell(row, "利用可能曜日")))):
        asides.append(f"利用できる日は{said}")
    away = [day for day in WEEK if day not in days] if days and read else []
    closed = re.sub(r"は休[館園業所室]$", "", closed) if closed else f"{'・'.join(away)}曜日" if away else None
    hours = re.sub(r"^0:00〜(?:0:00|23:59|24:00)(?=$|（)", "24時間", hours) if hours else None
    return _with_asides(hours, asides), closed


def _facility_category(row: Row, rules: CategoryRules) -> str | None:
    name, code = cell(row, "名称"), cell(row, "POIコード")
    if any(re.search(words, nfkc(name)) for _, words in rules):
        return category_of(name, rules)
    if code == PARK_CODE:
        return "park"
    found = category_of(name, FACILITY_CATEGORIES)
    return None if found == "park" and code else found


def _childcare_category(row: Row, also: str | None) -> str | None:
    kind, name = nfkc(cell(row, "種別")), nfkc(cell(row, "名称"))
    if also and re.search(also, f"{kind}\n{name}"):
        return "childcare"
    if re.search(ENROLLED, kind):
        return None
    if re.search(DROP_IN, kind):
        return "childcare"
    return "childcare" if re.search(DROP_IN, name) and not re.search(ENROLLED, name) else None


def _place(row: Row, category: str, city: str | None) -> Facts | None:
    name, (address, area) = tidy_text(_before_a_contact(cell(row, "名称"))), _placed(row, city)
    if not name or address is None or area is None:
        return None
    hours, closed = _hours(row)
    return {
        "kind": "spot" if category in SPOTS else "facility",
        "external_key": f"{area} {name}",
        "name": name,
        "city_slug": area,
        "category_slug": category,
        "address": _with_building(address, cell(row, "方書")),
        "hours_text": hours,
        "closed_days_text": closed,
        "official_url": _link(cell(row, "URL")),
    }


def _link(text: str) -> str | None:
    return web_page(re.sub(r"[^!-~]", " ", nfkc(text)))


def place_reader(category: Callable[[Row], str | None], silent: Sequence[str]) -> Reader:
    def places(rows: Sequence[Row], city: str | None, today: date) -> list[Facts]:
        placed = [
            (kind, _place(row, kind or "other", city), point)
            for row, point in zip(rows, _points(rows), strict=True)
            for kind in [category(row)]
        ]
        if not any(facts for _, facts, _ in placed):
            raise LookupError(f"CSVの{len(rows)}行に、この地域の市と区の住所が1つもない")
        found: dict[tuple[str, str], Facts] = {}
        for kind, facts, (latitude, longitude) in placed:
            if kind is None or facts is None:
                continue
            if kind in silent or facts["hours_text"] or facts["closed_days_text"]:
                same = (facts["external_key"], facts["address"])
                found.setdefault(same, facts | {"latitude": latitude, "longitude": longitude})
        shared = Counter(key for key, _ in found)
        for (key, address), facts in found.items():
            facts["external_key"] = f"{key} {address}" if shared[key] > 1 else key
        return sorted(found.values(), key=lambda facts: facts["external_key"])

    return places


def day_of(text: str) -> date | None:
    plain = nfkc(text).strip()
    found = _DATE.match(plain)
    if found is None or not _AFTER_A_DATE.fullmatch(plain, found.end()):
        return None
    if found["plain"]:
        numbers = int(plain[:4]), int(plain[4:6]), int(plain[6:8])
    else:
        since = 1 if found["of_era"] == "元" else int(found["of_era"] or 0)
        year = _ERAS[found["era"]] + since if found["era"] else int(found["year"])
        numbers = year, int(found["month"]), int(found["day"])
    try:
        return date(*numbers)
    except ValueError:
        return None


def _clock(text: str) -> time | None:
    found = re.match(r"(\d{1,2}):(\d{2})", tidy_hours(_on_a_24_hour_clock(text)) or "")
    return time(int(found[1]), int(found[2])) if found and int(found[1]) < 24 and int(found[2]) < 60 else None


def _times(row: Row) -> tuple[str | None, str | None]:
    begin, end = _clock(cell(row, "開始時間")), _clock(cell(row, "終了時間"))
    if begin is None or (begin == time(0) and end in (None, time(0), time(23, 59))):
        return None, None
    return f"{begin:%H:%M}", f"{end:%H:%M}" if end and end > begin else None


def _held(row: Row) -> Facts | None:
    said = cell(row, "終了日")
    first = day_of(cell(row, "開始日"))
    last = day_of(said) if said else first
    if first is None or last is None or last < first:
        return None
    note = nfkc(cell(row, "開始日時特記事項"))
    start, end = _times(row)
    return {
        "starts_on": first.isoformat(),
        "ends_on": last.isoformat(),
        "start_time": start,
        "end_time": end,
        "days_known": first == last or bool(_EVERY_DAY.search(note) and not _BUT_NOT.search(note)),
    }


def _fee(row: Row, name: str) -> tuple[bool | None, str | None]:
    basic = re.sub(r"[,円\s]", "", nfkc(cell(row, "料金（基本）")))
    detail, kind = nfkc(cell(row, "料金（詳細）")), nfkc(cell(row, "料金種別"))
    if basic.isdigit():
        if int(basic) == 0 and kind.startswith("有料"):
            free, fee = fee_of(name, detail) if detail else (None, None)
            return None if free else free, without_contact(fee)
        amount = f"{int(basic):,}円"
        said = [detail, amount] if int(basic) and re.search(r"\d\s*円", detail) else [amount, detail]
    else:
        said = [basic, detail or kind]
    free, fee = fee_of(name, *said)
    return free, without_contact(fee)


def _status(row: Row, title: str) -> str:
    state = re.fullmatch(
        r"(?:開催)?(中止|延期)(?:です|(?:に|と)なりました|(?:いた)?しました)?。?", nfkc(cell(row, "状態")).strip()
    )
    said = {"中止": "cancelled", "延期": "postponed"}[state[1]] if state else "unknown"
    return status_in_title(title) or said


def _is_online(row: Row, title: str) -> bool:
    if cell(row, "所在地_連結表記"):
        return False
    return bool(_ONLINE.search(nfkc(f"{title} {cell(row, '場所名称')}")) or _YES.fullmatch(nfkc(cell(row, "Web開催"))))


def _event(row: Row, city: str | None) -> Facts | None:
    marked = event_name(_DATE_AT_HEAD.sub("", nfkc(_before_a_contact(cell(row, "イベント名")))))
    name = _DATE_AT_HEAD.sub("", without_status(marked))
    address, area = _placed(row, city)
    if not name or area is None:
        return None
    venue = without_contact(tidy_text(re.sub(r"^[［\[【][^］\]】]*[］\]】]", "", cell(row, "場所名称")))) or None
    free, fee = _fee(row, name)
    audiences = [tidy_text(part) for part in re.split(r"[、,，;；\n]", cell(row, "対象者")) if part.strip()]
    return {
        "external_key": " ".join(filter(None, [area, name, venue])),
        "name": name,
        "city_slug": area,
        "address": address,
        "venue_name": venue,
        "event_status": _status(row, marked),
        "is_free": free,
        "fee_text": fee,
        "audiences": [part for part in audiences if without_contact(part)],
        "official_url": _link(cell(row, "URL")) or _link(cell(row, "コンテンツURL")),
        "application_url": _link(cell(row, "申込URL")) or _link(cell(row, "参加申込方法")),
    }


def _one_event(dates: Sequence[tuple[Facts, Facts]]) -> Facts:
    on = [pair for pair in dates if pair[0]["event_status"] == "unknown"] or list(dates)
    first = on[0][0]
    empty = {name: [] if name == "audiences" else None for name in first}
    if any(facts["event_status"] != first["event_status"] for facts, _ in on):
        empty["event_status"] = "unknown"
    agreed = {
        name: value if all(facts[name] == value for facts, _ in on) else empty[name] for name, value in first.items()
    }
    if agreed["latitude"] is None or agreed["longitude"] is None:
        agreed |= {"latitude": None, "longitude": None}
    return agreed | {"occurrences": [held for _, held in on]}


def events(rows: Sequence[Row], city: str | None, today: date) -> list[Facts]:
    dates: dict[str, list[tuple[Facts, Facts]]] = {}
    read = [(row, _event(row, city), point) for row, point in zip(rows, _points(rows), strict=True)]
    if not any(facts for _, facts, _ in read):
        raise LookupError(f"CSVの{len(rows)}行に、この地域の市と区の催しが1つもない")
    for row, facts, (latitude, longitude) in read:
        title = cell(row, "イベント名")
        held = _held(row)
        if facts is None or held is None or held["ends_on"] < today.isoformat() or _is_online(row, title):
            continue
        if NOT_AN_EVENT.search(nfkc(title)) or NOT_LISTED.search(event_name(title)):
            continue
        facts |= {"latitude": latitude, "longitude": longitude}
        dates.setdefault(facts["external_key"], []).append((facts, held))
    in_order = {key: sorted(pairs, key=lambda pair: json.dumps(pair[::-1])) for key, pairs in dates.items()}
    return [_one_event(pairs) for _, pairs in sorted(in_order.items())]


@dataclass(frozen=True)
class OpenDataSetAdapter:
    spec: SourceSpec
    csv: str
    needs: Sequence[str]
    read: Reader
    city: str | None = None
    today: Callable[[], date] = japan_today

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        city = HERE.area_name(self.city)
        if self.city and city is None:
            raise LookupError(f"{self.spec.slug}のcityに書かれた{self.city}が、area.jsonにない")
        page = self.spec.url
        url = self.csv
        if not re.match("https?://", url):
            url = file_on(fetcher.get(page).body.decode("utf-8", "replace"), page, url)
        document = fetcher.get(url)
        facts = self.read(_table(document.body, self.needs), city, self.today())
        if not facts:
            raise LookupError(f"{self.spec.name}のCSVに、載せるものがない: {url}")
        return [as_json(document, page, facts)]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [record for row in json.loads(document.body) if (record := self._record(row, context.today))]

    def _record(self, facts: Mapping[str, Any], today: date) -> Record | None:
        if "occurrences" not in facts:
            return PlaceRecord(source_url=self.spec.url, **facts)
        held = [Occurrence(**row) for row in facts["occurrences"]]
        ahead = [occurrence for occurrence in held if occurrence.ends_on >= today]
        return EventRecord(source_url=self.spec.url, **{**facts, "occurrences": ahead}) if ahead else None


def _spec(
    slug: str, name: str, page: str, license: str, attribution: str | None, fetch_interval: timedelta, notes: str
) -> SourceSpec:
    return SourceSpec(
        slug=slug,
        name=name,
        url=page,
        fetch_method="csv",
        license=license,
        attribution=attribution or f"{name}（{license}）を加工して作成",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=fetch_interval,
        open_data=True,
        notes=notes,
    )


def facility_list(
    slug: str,
    name: str,
    page: str,
    csv: str,
    *,
    city: str | None = None,
    categories: CategoryRules = (),
    license: str = CC_BY,
    attribution: str | None = None,
    fetch_interval: timedelta = timedelta(days=7),
) -> OpenDataSetAdapter:
    notes = (
        "名前から、図書館、公民館、ホール、体育館、博物館、公園などを選ぶ。"
        "役所、学校、病院、保育所と、時間も休みも書かれていない施設は載せない。"
        "電話番号と説明は使わない"
    )
    return OpenDataSetAdapter(
        spec=_spec(slug, name, page, license, attribution, fetch_interval, notes),
        csv=csv,
        needs=PLACE_NEEDS,
        read=place_reader(lambda row: _facility_category(row, tuple(categories)), silent=("park",)),
        city=city,
    )


def childcare_list(
    slug: str,
    name: str,
    page: str,
    csv: str,
    *,
    city: str | None = None,
    also: str | None = None,
    license: str = CC_BY,
    attribution: str | None = None,
    fetch_interval: timedelta = timedelta(days=7),
) -> OpenDataSetAdapter:
    notes = (
        "児童館、子育て支援センター、つどいの広場のような、親子が立ち寄れる所だけを使う。"
        "保育所、幼稚園、学童保育は載せない。"
        "電話番号と団体名は使わない"
    )
    return OpenDataSetAdapter(
        spec=_spec(slug, name, page, license, attribution, fetch_interval, notes),
        csv=csv,
        needs=PLACE_NEEDS,
        read=place_reader(lambda row: _childcare_category(row, also), silent=("childcare",)),
        city=city,
    )


def event_list(
    slug: str,
    name: str,
    page: str,
    csv: str,
    *,
    city: str | None = None,
    license: str = CC_BY,
    attribution: str | None = None,
    fetch_interval: timedelta = timedelta(days=1),
) -> OpenDataSetAdapter:
    notes = (
        "終わっていない催しの名前、日時、会場、位置、料金、対象、公式ページと申込みのURLを使う。"
        "説明文、主催者、連絡先は使わず、保存もしない。"
        "オンラインだけの催し、募集、休館のお知らせは載せない"
    )
    return OpenDataSetAdapter(
        spec=_spec(slug, name, page, license, attribution, fetch_interval, notes),
        csv=csv,
        needs=EVENT_NEEDS,
        read=events,
        city=city,
    )
