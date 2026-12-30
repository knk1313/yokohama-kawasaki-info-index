import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from info_pipeline.adapters.base import (
    ExtractContext,
    FetchedDocuments,
    FetchFailure,
    PermanentExtractError,
    SourceSpec,
)
from info_pipeline.adapters.kanagawa_parks import read_parks
from info_pipeline.adapters.standard_facilities import (
    Row,
    area_of,
    as_json,
    cell,
    full_width_brackets,
    keyed,
    position,
    read_table,
    web_page,
)
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.records import PlaceRecord, Record
from info_pipeline.texts import clean_address, nfkc, one_line, tidy_closed, tidy_hours, tidy_text

PAGE = "https://www.city.kawasaki.jp/170/page/0000116229.html"
CSV_URL = "https://www.city.kawasaki.jp/170/cmsfiles/contents/0000116/116229/141305_public_facility.csv"
PARKS_URL = f"{CSV_URL}#parks"
NEEDS = ("ID", "名称", "所在地_連結表記", "緯度", "経度", "開始時間", "終了時間", "利用可能時間特記事項", "URL")
PARK_CODE = "1003"
PARK_NAME = re.compile("(?:公園|緑地|緑道)(?!センター)")
CATEGORIES = (
    ("museum", "ミュージアム|美術館|博物館|科学館|平和館|民家園|(?<!石川)記念館|ギャラリー|宿交流館|エコ暮らし"),
    ("other", "公文書館|資料室|情報文化センター|動物愛護センター|温暖化防止活動推進センター"),
    ("culture", "ホール|能楽堂|アート|プラザソル|文化総合センター|ふるさと館|国際交流センター"),
    ("sports", "アリーナ|スポーツセンター|武道館|余熱利用|健康づくりセンター"),
    (
        "community-center",
        "市民館|会館|生涯学習|市民プラザ|市民活動センター|男女共同参画センター|総合福祉センター",
    ),
)
WEEK = "月火水木金土日"
_SPAN = r"\d{1,2}:\d{2}〜\d{1,2}:\d{2}"
_CLOCK_SAID = re.compile(r"(?:午前|午後)?\s*\d{1,2}(?:時半|時\d{1,2}分|時|:\d{2})")
LONGEST_ASIDE = 60
_FOR_DAYS = re.compile(rf"(?P<place>[^\d、（）]*)(?P<span>{_SPAN})(?:（(?P<days>[^）]*)）)?")


def category_of(name: str) -> str | None:
    return next((slug for slug, words in CATEGORIES if re.search(words, nfkc(name))), None)


def is_park(row: Row) -> bool:
    code = cell(row, "POIコード")
    return code == PARK_CODE if code else bool(PARK_NAME.search(cell(row, "名称")))


def _clock(text: str) -> str:
    found = re.match(r"0?(\d{1,2}):(\d{2})", nfkc(text))
    return f"{found[1]}:{found[2]}" if found else ""


def _days(text: str) -> str:
    plain = re.sub(r"(?<=[土日])曜日?", "", text).replace("、", "・")
    plain = re.sub(r"土日", "土・日", plain)
    plain = re.sub(r"(?<=日)・?祝日?$", "・祝日", plain)
    return plain


def _weekly_closed(closed: str | None) -> str:
    plain = re.sub(r"（[^）]*）|第\d[^、]*|[^、]*月の[^、]*|毎月[^、]*", "", closed or "")
    listed = (re.fullmatch(rf"([{WEEK}・]+)曜日", part) for part in re.split("[、。]", plain))
    return "".join(day for found in listed if found for day in found[1] if day in WEEK)


def _split_hours(said: str, closed: str | None) -> str | None:
    text = re.sub(r"日曜、祝日", "日・祝日", tidy_hours(said) or "")
    parts = list(_FOR_DAYS.finditer(text))
    if not parts or re.sub(r"[、\s]", "", _FOR_DAYS.sub("", text)):
        return text or None
    named = "".join(_days(part["days"] or "") for part in parts)
    away = _weekly_closed(closed) + named
    rest = "".join(day for day in WEEK if day not in away)
    several = len(parts) > 1
    said_parts = []
    for part in parts:
        days = _days(part["days"] or "")
        if not days and several and not part["place"] and named and rest:
            days = f"{rest[0]}〜{rest[-1]}" if len(rest) > 2 and rest in WEEK else "・".join(rest)
        season = "は" if days.endswith("月") else " " if days else ""
        said_parts.append(f"{part['place']}{'は' if part['place'] else ''}{days}{season}{part['span']}")
    return "、".join(said_parts)


def _holiday_rule(match: re.Match[str]) -> str:
    before, inside = match["before"], match["inside"]
    if not re.search("祝|休日", inside) or inside.startswith("原則") or before.endswith("祝日"):
        return match[0]
    if re.search("平日|休日でない日", inside):
        return f"{before}（祝日の場合は翌平日）"
    if "翌" in inside and "祝日の翌日" not in inside:
        return f"{before}（祝日の場合は翌日）"
    if re.search("開[館園]|除く", inside):
        opens = "開園" if "開園" in inside else "開館"
        return f"{before}（{'土・日曜日に当たる' if before.endswith('翌日') else '祝日の'}場合は{opens}）"
    return match[0]


def _closed_days(text: str) -> str | None:
    value = nfkc(one_line(text)).replace("(", "（").replace(")", "）")
    value = re.sub("年末年始 *（年末年始", "年末年始", value)
    value = re.sub("（(?:施設|設備)点検日）", "", value)
    value = re.sub(r"(?:施設|設備)点検日（毎月(第\d.曜日)※([^）]*)）", r"\1（\2）", value)
    value = re.sub(r"※([^※]*?)等?は休館$", r"（\1は休館）", value)
    value = re.sub("^休[館園]日?は", "", value).replace("臨時休園あり", "臨時休園日")
    value = re.sub(r"(?<=[月火水木金土日]曜)(?=（|$)", "日", value)
    if "、" not in value:
        value = re.sub("(?<=日)・(?=祝日|[月火水木金土日]曜日に|年末年始)|(?<=年始)・", "、", value)
    value = re.sub("^月火・", "月・火曜日、", value)
    value = re.sub(r"(?P<before>[^、（）]*)（(?P<inside>[^（）]*)）", _holiday_rule, value)
    tidied = re.sub(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", r"\1月\2日", tidy_closed(value) or "")
    return tidied.strip("、。 ") or None


@dataclass(frozen=True)
class Notes:
    hours: str | None = None
    entry: str | None = None
    reception: str | None = None
    closing: tuple[str, ...] = ()
    closed: str | None = None
    holidays: tuple[str, ...] = ()
    unread_hours: tuple[str, ...] = ()


def notes_of(text: str) -> Notes:
    parts = [part.strip() for part in re.split(r"。(?![^（(]*[)）])|\r?\n| / |、(?=休館は)", text) if part.strip()]
    found: dict[str, list[str]] = {}
    for part in parts:
        plain = nfkc(part).strip("※ ")
        both = re.fullmatch(r"受付\s*:?\s*(\S+?)、利用\s*:?\s*(\S+)", plain)
        if both:
            kinds = [("reception", both[1]), ("hours", both[2])]
        elif plain.startswith("利用可能時間は"):
            kinds = [("hours", part.removeprefix("利用可能時間は"))]
        elif plain.startswith("入場は"):
            kinds = [("entry", part.removeprefix("入場は"))]
        elif re.search(r"閉館|終了時刻は", plain) and "休館" not in plain:
            kinds = [("closing", plain)]
        elif re.search(r"休館|休園|休室|館日は|年中無休|(?:日|始).*除く", plain):
            kinds = [("closed", part)]
        elif re.search(r"祝日|休日", plain) and re.search("平日|休日でない日|翌日|開[館園]", plain):
            kinds = [("holidays", plain)]
        elif re.search(r"\d(?::\d{2}|時)", plain):
            kinds = [("unread_hours", plain)]
        else:
            continue
        for kind, said in kinds:
            found.setdefault(kind, []).append(said)
    return Notes(
        hours="、".join(found.get("hours", [])) or None,
        entry=next(iter(found.get("entry", [])), None),
        reception=next(iter(found.get("reception", [])), None),
        closing=tuple(found.get("closing", [])),
        closed="。".join(_closed_days(part) or "" for part in found.get("closed", [])) or None,
        holidays=tuple(found.get("holidays", [])),
        unread_hours=tuple(found.get("unread_hours", [])),
    )


def _with_holiday_rule(closed: str | None, said: str) -> str:
    plain = re.sub("国民の(?=休日|祝日)", "", said)
    found = re.fullmatch(
        r"(?P<days>.+?)が(?:祝日|休日)(?:に当たる|の)?(?:とき|場合)は、?(?:その)?"
        r"(?:(?P<open>開[館園])|(?P<next>翌日)|直後の休日でない日|翌平日|直後の平日)",
        plain,
    )
    items = (closed or "").split("、")
    if found and found["open"] and "祝日" in items:
        items[items.index("祝日")] = f"祝日（{found['days']}に当たる場合は{found['open']}）"
        return "、".join(items)
    days = re.split("[、・]", found["days"]) if found and not found["open"] else []
    if days and set(days) <= set(items):
        rule = f"（祝日の場合は{'翌日' if found and found['next'] else '翌平日'}）"
        return "、".join(f"{item}{rule}" if item in days else item for item in items)
    return "。".join([*filter(None, [closed]), tidy_text(said)])


def _early_closing(said: str) -> tuple[str, list[str], str] | None:
    clocks = _CLOCK_SAID.findall(said)
    who = re.sub(r"閉館(?:時間)?は?|終了時刻は|まで|です|に(?=\s*$)", "", _CLOCK_SAID.sub("", nfkc(said)))
    who = re.sub(r"\s|曜日?|は(?=$|[日土祝])", "", who)
    dates = re.findall(r"(\d{1,2})[/月](\d{1,2})日?", who)
    days = re.sub(r"\d{1,2}[/月]\d{1,2}日?|[、・は]", "", who).replace("祝日", "祝").replace("平日", "月火水木金")
    if len(clocks) != 1 or not re.fullmatch(f"[{WEEK}祝]*", days) or not (days or dates):
        return None
    return days, [f"{int(month)}月{int(day)}日" for month, day in dates], tidy_hours(clocks[0]) or ""


def _closing_text(said: str) -> str:
    no_use = re.fullmatch(r"(.+?)(?:の)?利用の無い日の?(?:終了時刻は|は|閉館は)(.+?)(?:まで|閉館)?", said)
    until = tidy_hours(no_use[2]) if no_use and _CLOCK_SAID.fullmatch(no_use[2]) else None
    return f"{no_use[1]}の利用がない日は{until}まで" if no_use and until else tidy_text(said)


def _day_label(days: str) -> str:
    plain = "".join(day for day in WEEK if day in days)
    label = f"{plain[0]}〜{plain[-1]}" if len(plain) > 2 and plain in WEEK else "・".join(plain)
    return "・".join(filter(None, [label, "祝日" if "祝" in days else ""]))


def hours_and_closed(row: Row) -> tuple[str | None, str | None]:
    notes = notes_of(cell(row, "利用可能時間特記事項"))
    closed = notes.closed
    opens, closes = _clock(cell(row, "開始時間")), _clock(cell(row, "終了時間"))
    hours = _split_hours(notes.hours, closed) if notes.hours else f"{opens}〜{closes}" if opens and closes else None
    asides = [f"最終入館は{tidy_hours(notes.entry) or ''}まで"] if notes.entry else []
    if notes.reception:
        asides.append(f"受付は{tidy_hours(notes.reception)}")
    for said in notes.closing:
        early = _early_closing(said)
        if not early or (early[0] and hours != f"{opens}〜{closes}"):
            asides.append(_closing_text(said))
            continue
        days, dates, until = early
        rest = "".join(day for day in WEEK if day not in days + _weekly_closed(closed))
        if days and rest:
            hours = f"{_day_label(rest)} {opens}〜{closes}、{_day_label(days)} {opens}〜{until}"
        asides += [f"{day}は{until}まで" for day in dates]
    asides += [tidy_text(said) for said in notes.unread_hours]
    if hours and any(len(aside) > LONGEST_ASIDE for aside in asides):
        hours = None
    elif hours and asides:
        hours += f"（{'。'.join(asides)}）"
    open_days = cell(row, "利用可能曜日")
    away = [day for day in WEEK if day not in open_days] if set(open_days) <= set(WEEK) and open_days else []
    if away and closed and not re.search(f"[{WEEK}]曜|月・火", closed):
        closed = f"{'・'.join(away)}曜日、{closed}"
    for said in notes.holidays:
        closed = _with_holiday_rule(closed, said)
    return hours, closed


def facility_facts(rows: Sequence[tuple[str, Row]]) -> list[dict[str, Any]]:
    facts = []
    for key, row in rows:
        name, area = tidy_text(cell(row, "名称")), area_of(cell(row, "所在地_連結表記"))
        category = category_of(name)
        hours, closed = hours_and_closed(row)
        if category is None or area is None or is_park(row) or not (hours or closed):
            continue
        latitude, longitude = position(cell(row, "緯度"), cell(row, "経度"))
        facts.append(
            {
                "id": key,
                "name": name,
                "area": area,
                "category": category,
                "address": clean_address(cell(row, "所在地_連結表記")),
                "hours": hours,
                "closed": closed,
                "latitude": latitude,
                "longitude": longitude,
                "url": web_page(cell(row, "URL")),
            }
        )
    if not facts:
        raise LookupError("川崎市の公共施設のCSVに、出かけ先になる施設がない")
    return facts


def park_key(name: str, area: str) -> tuple[str, str]:
    return re.sub(r"[\s・]|（.*?）", "", full_width_brackets(name)).replace("ヶ", "ケ"), area


def park_facts(rows: Sequence[tuple[str, Row]], elsewhere: Collection[tuple[str, str]]) -> list[dict[str, Any]]:
    facts = []
    for key, row in rows:
        name, area = tidy_text(cell(row, "名称")), area_of(cell(row, "所在地_連結表記"))
        if not name or area is None or not is_park(row) or park_key(name, area) in elsewhere:
            continue
        address = clean_address(re.sub("[,，]", "・", cell(row, "所在地_連結表記")))
        facts.append({"id": key, "name": name, "area": area, "address": re.sub(r"(?<=\d) (?=[・、])", "", address)})
    if not facts:
        raise LookupError("川崎市の公共施設のCSVに、公園の行がない")
    return facts


@dataclass(frozen=True)
class KawasakiFacilitiesAdapter:
    spec: SourceSpec

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        document = fetcher.get(CSV_URL)
        rows = keyed(read_table(document.body, NEEDS))
        facilities = as_json(document, CSV_URL, facility_facts(rows))
        try:
            listed = json.loads(read_parks(fetcher).body)
        except Exception as error:
            return FetchedDocuments([facilities], [FetchFailure(PARKS_URL, f"県の公園の一覧を読めない: {error!r}")])
        elsewhere = {park_key(park["name"], park["area"]) for park in listed}
        return FetchedDocuments([facilities, as_json(document, PARKS_URL, park_facts(rows, elsewhere))])

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        rows = json.loads(document.body)
        if document.url == CSV_URL:
            return [_facility(row) for row in rows]
        if document.url == PARKS_URL:
            return [_park(row) for row in rows]
        raise PermanentExtractError(f"川崎市の公共施設の文書ではない: {document.url}")


def _facility(row: dict[str, Any]) -> PlaceRecord:
    return PlaceRecord(
        kind="spot" if row["category"] == "museum" else "facility",
        external_key=row["id"],
        source_url=PAGE,
        name=row["name"],
        city_slug=row["area"],
        category_slug=row["category"],
        address=row["address"],
        latitude=row["latitude"],
        longitude=row["longitude"],
        hours_text=row["hours"],
        closed_days_text=row["closed"],
        official_url=row["url"],
    )


def _park(row: dict[str, Any]) -> PlaceRecord:
    return PlaceRecord(
        kind="spot",
        external_key=row["id"],
        source_url=PAGE,
        name=row["name"],
        city_slug=row["area"],
        category_slug="park",
        address=row["address"],
    )


KAWASAKI_FACILITIES = KawasakiFacilitiesAdapter(
    spec=SourceSpec(
        slug="kawasaki-facilities",
        name="川崎市「公共施設」オープンデータ",
        url=PAGE,
        fetch_method="csv",
        license="CC BY 4.0",
        attribution="川崎市「公共施設」（CC BY 4.0）を加工して作成",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=7),
        open_data=True,
        notes="市民館、ホール、スポーツ施設、博物館などと、公園、緑地、緑道を使う。役所、処理場、診療所と、時間も休みも書かれていない施設は使わない。公園は名前と住所だけで、県の公園データ一覧に同じ区の同じ名前があれば載せない。電話番号と説明は使わない",
    )
)
