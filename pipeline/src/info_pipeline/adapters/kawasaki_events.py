import json
import re
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx

from info_pipeline.adapters.base import ExtractContext, FetchedDocuments, FetchFailure, SourceSpec
from info_pipeline.adapters.kawasaki_days import Session, sessions
from info_pipeline.adapters.standard_facilities import area_of, as_json
from info_pipeline.clock import japan_today
from info_pipeline.event_categories import FOR_GROWN_UPS, NOT_AN_EVENT, classify_event
from info_pipeline.event_status import status_in_title, without_status
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.municipalities import CITIES, WARDS, ward_slug
from info_pipeline.records import EventRecord, Occurrence, Record, in_region
from info_pipeline.texts import FLOORS, NOT_LISTED, clean_address, event_name, fee_of, nfkc, one_line, said_audiences

API = "https://eventapp.city.kawasaki.jp/data/api/v1/events"
ABOUT = "https://www.city.kawasaki.jp/170/page/0000111012.html"
DAYS_AHEAD = 365
MOST_PAGES = 30
NEEDS = ("title", "date_list", "place", "place_adr", "created_date", "target", "type1", "cost_ext")
UNSPECIFIED = "指定なし"

_TRIP = "キャンプ|ツアー|ステイ|合宿|旅行|登山|ハイキング|ハイク"
NOT_HERE = re.compile(
    f"[駅前]発着|高原.*(?:{_TRIP})|(?:{_TRIP}).*高原|(?<![室屋]内)(?<!ウイ)(?<!ウィ)スキー(?:{_TRIP}|教室|体験|スクール|の旅)"
)
_STATE = (
    r"(?:(?:只今|現在)?(?:満席|満員|定員(?:に達しました|到達)?|受付|申込み?|募集|予約|参加者|空き|残り?席?|締め?切り?|キャンセル待ち|"
    r"追加|終了|開始|間近|中|済み?|わずか|あり|あと|\d+[席名]|まで|しました|いたしました|です|となりました|になりました|の|は|に|を|好評|"
    r"new|update|更新|変更|重要|お知らせ)[!。・、]*)+"
)
STATE_NOTES = re.compile(rf"[【\[(<]{_STATE}[】\])>]|[※☆★◎●→]{_STATE}$|(?<=\S)\s+{_STATE}$", re.IGNORECASE)
CLOSED_FOR_ENTRY = re.compile("申込(?:み|受付)?(?:は|を)?終了")
FORMS = re.compile(r"forms\.(?:gle|cloud\.microsoft|office\.com)|docs\.google\.com/forms|logoform\.jp|qrqrq\.com")
CENTER = re.compile(r"[^\s【】「」『』]+?こども文化センター")
CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.\w|(?<!\d)0\d{1,4}[-‐－ー(（]\d{1,4}[-‐－ー)）]\d{3,4}(?!\d)|(?<!\d)0\d{9,10}(?!\d)"
)
WARD_BOUNDS = {
    "kawasaki-kawasaki": (35.47, 35.56, 139.67, 139.82),
    "kawasaki-saiwai": (35.52, 35.57, 139.64, 139.72),
    "kawasaki-nakahara": (35.54, 35.60, 139.61, 139.69),
    "kawasaki-takatsu": (35.56, 35.62, 139.57, 139.65),
    "kawasaki-miyamae": (35.56, 35.62, 139.53, 139.62),
    "kawasaki-tama": (35.59, 35.65, 139.50, 139.61),
    "kawasaki-asao": (35.56, 35.64, 139.44, 139.55),
}
CHILDRENS_LABEL = "子ども・子育て"
GROWN_UPS = {"大学生", "社会人", "高齢者"}
CATEGORY_LABELS = (
    ("祭り", "festival"),
    ("スポーツ", "sports"),
    ("音楽", "music-culture"),
    ("文化・芸術", "music-culture"),
    ("仕事・ビジネス", "it-business"),
    ("学び・講座", "exhibition-workshop"),
    ("体感・体験", "exhibition-workshop"),
    ("コミュニティ・交流", "community"),
)


def split_place(raw: str, ward: str) -> tuple[str | None, str | None]:
    text = clean_address(raw)
    if not text:
        return None, None
    before_number = re.match(r"\D*", text)
    names = "|".join(WARDS["kawasaki"])
    wards = list(re.finditer(rf"(?:川崎市)?({names})", before_number[0] if before_number else ""))
    if wards:
        text = f"川崎市{wards[-1][1]}{text[wards[-1].end() :]}"
    elif not text.startswith(tuple(CITIES.values())):
        text = f"川崎市{ward}{text}"
    if re.match(r"(?:横浜市|川崎市)\s*\d", text):
        return None, re.sub(r"^\D+[\d\-]+(?:丁目[\d\-]*)?\s*", "", text) or None
    found = re.match(r"(\S+?\d(?:[\d\-]|丁目|番地?|号|の(?=\d)|ー(?=\d))*)\s*(.*)$", re.sub("-{2,}", "-", text))
    if not found:
        return text, None
    venue = re.sub(r"[(（]地図参照[)）]|ほか$|[(（]以下、.*|^外 |^内$", "", found[2]).strip(" 　、")
    venue = FLOORS.sub("", re.sub(r"^ノクティ\S*\s*(?:\d+F・\d+F|\d+階|\d+F)?\s*", "", venue)).strip()
    venue = re.sub(r"\(([^()]*)\)", r"（\1）", venue)
    return found[1], venue if len(venue) > 1 else None


_ENDS_AS_A_PLACE = r"(?:館|センター|ホール|プラザ|ビル|公園|広場|コーナー|学校|ふれあい舎)"
_PLACES_IN_NOTES = (
    re.compile(r"会場】?\s*:?\s*(?P<place>[^\s:※。(]*[^\s:※。(\d][^\s:※。(]*)"),
    re.compile(rf"(?P<place>[^\s。、]{{0,20}}?{_ENDS_AS_A_PLACE}[^\s。、]{{0,8}}?)(?:にて|で)(?:実施|開催|展示)"),
    re.compile(rf"(?:^|[\n。])\s*(?P<place>[^\s\d。、:【】]{{2,20}}{_ENDS_AS_A_PLACE})\s*(?=$|[\n※])"),
    re.compile(r"(?P<place>[^\s\d。、・:]{1,4}[区市町])(?:コース|会場)"),
)
SEVERAL_PLACES = re.compile(r"(?:施設|会場|園|各回|日)により|各(?:施設|会場|園)|受入れ?(?:可能な)?施設")
OFFICE_ONLY = re.compile(r"[(（](?:事務局|(?:お)?問い?合わ?せ先?|申込み?先|連絡先|受付窓口|主催者?)[)）]\s*")


def _bare(name: str) -> str:
    return re.sub(r"[\s　・]|\([^()]*\)", "", nfkc(name)).replace("川崎市", "")


def _named_places(note: str) -> list[str]:
    return [found["place"] for pattern in _PLACES_IN_NOTES for found in pattern.finditer(note)]


def _is_here(row: Mapping[str, Any], place: str) -> bool:
    return _bare(place) in _bare(clean_address(str(row["place_adr"] or "")))


def _places_elsewhere(row: Mapping[str, Any], notes: Sequence[str], has_venue: bool) -> list[str]:
    listed = [clean_address(str(place.get("venue_address") or "")) for place in row.get("event_location") or []]
    named = {place for note in notes for place in _named_places(note)}
    places = [*listed, *(sorted(named) if has_venue or len(named) > 1 else ())]
    return [place for place in places if not _is_here(row, place)]


def _is_moved(row: Mapping[str, Any], note: str) -> bool:
    named = _named_places(note)
    return bool(named) and not any(_is_here(row, place) for place in named)


def _is_at_home(center: str, address: str, homes: Mapping[str, str]) -> bool:
    name = center.removeprefix("川崎市")
    return homes[name] == address if name in homes else name.removesuffix("こども文化センター") in address


def center_homes(rows: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    said: dict[str, Counter[str]] = {}
    for row in rows:
        address, venue = split_place(str(row.get("place_adr") or ""), str(row.get("place") or ""))
        named, titled = CENTER.search(venue or ""), CENTER.match(one_line(str(row.get("title") or "")))
        for found, weight in ((named, 1000), (titled, 1)):
            if found and address:
                said.setdefault(found[0].removeprefix("川崎市"), Counter())[address] += weight
    return {center: seen.most_common(1)[0][0] for center, seen in said.items() if seen.most_common(1)[0][1] > 1}


def category_of(name: str, audiences: Sequence[str], labels: Sequence[str], venue: str | None = None) -> str:
    named = classify_event(name, audiences)
    if named:
        return named
    subject = next((slug for label, slug in CATEGORY_LABELS if label in labels), "other")
    grown_ups = bool(GROWN_UPS & set(audiences) or FOR_GROWN_UPS.search(nfkc(name)))
    at_a_center = bool(re.search("こども文化センター$", venue or ""))
    about_children = CHILDRENS_LABEL in labels and (audiences or subject not in ("festival", "music-culture"))
    return "kids" if not grown_ups and (at_a_center or about_children) else subject


def _listed_words(value: object) -> list[str]:
    return [word for word in str(value or "").split(",") if word and word != UNSPECIFIED]


def _pages(row: Mapping[str, Any]) -> tuple[str | None, str | None]:
    links = [str(row.get("open_url") or ""), *(str(link.get("rel_url") or "") for link in row.get("rel_list") or [])]
    links = [link.strip() for link in links if re.match(r"https?://\S+$", link.strip())]
    entries = (str(entry.get("entry_url") or "").strip() for entry in row.get("entry_list") or [])
    forms = [link for link in links if FORMS.search(link)] + [e for e in entries if re.match(r"https?://\S+$", e)]
    page = next((link for link in links if not FORMS.search(link)), None)
    return page, next((form for form in forms if form != page), None)


def _position(row: Mapping[str, Any], area: str) -> tuple[float | None, float | None]:
    try:
        lat, lon = float(row.get("place_lat") or 0), float(row.get("place_lon") or 0)
    except (TypeError, ValueError):
        return None, None
    south, north, west, east = WARD_BOUNDS.get(area, (-90.0, 90.0, -180.0, 180.0))
    inside = in_region(lat, lon) and south < lat < north and west < lon < east
    return (lat, lon) if inside else (None, None)


def _status(row: Mapping[str, Any], title: str) -> str:
    said = str(row.get("status") or "")
    for word, status in (("中止", "cancelled"), ("延期", "postponed")):
        if word in said:
            return status
    return status_in_title(title) or ("scheduled" if said == "公開中" else "unknown")


def _opening_hours(session: Session) -> bool:
    if not session.start or not session.end:
        return False
    begin, end = (datetime.combine(date.min, time.fromisoformat(clock)) for clock in (session.start, session.end))
    return end - begin >= timedelta(hours=7)


def event_facts(row: Mapping[str, Any], homes: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    raw = one_line(str(row["title"] or ""))
    marked = event_name(raw)
    name = without_status(marked)
    ward, address_text = str(row["place"] or ""), str(row["place_adr"] or "")
    listed_under = ward_slug("kawasaki", ward) or area_of(clean_address(address_text))
    if not name or listed_under is None:
        return None
    address, venue = split_place(OFFICE_ONLY.sub(" ", nfkc(address_text)), ward)
    area = area_of(address or "") or listed_under
    if "オンライン" in name and not address_text.strip():
        return None
    if any(words.search(nfkc(marked)) for words in (NOT_AN_EVENT, NOT_LISTED, NOT_HERE, CLOSED_FOR_ENTRY)):
        return None
    dates = [day for day in row["date_list"] or [] if day.get("date")]
    held = sessions(dates, name)
    if not held:
        return None
    if "こども文化センター" in name and any(_opening_hours(session) for session in held):
        held = [Session(s.starts_on, s.ends_on, None, None, s.days_known) for s in held]
    notes = list(dict.fromkeys(nfkc(str(day.get("time_ext") or "")) for day in dates))
    seen_free = [line for note in notes for line in re.split(r"[\r\n。]", note) if "観覧無料" in line]
    free, fee = fee_of(name, str(row["cost_ext"] or ""), *seen_free)
    audiences = _listed_words(row["target"])
    latitude, longitude = _position(row, area)
    center = CENTER.match(name)
    elsewhere = _places_elsewhere(row, notes, has_venue=venue is not None)
    if (
        venue is None
        and address
        and center
        and not any(map(_named_places, notes))
        and _is_at_home(center[0], address, homes or {})
    ):
        venue = center[0]
    office = bool(OFFICE_ONLY.search(nfkc(address_text)))
    if elsewhere or office or SEVERAL_PLACES.search("\n".join(notes)):
        one_day = held[0].starts_on == held[-1].ends_on
        venue = None if one_day or all(_is_moved(row, note) for note in notes) else venue
        venue = f"{venue}ほか" if venue and not office else venue
        area = area if elsewhere and {area_of(place) for place in elsewhere} == {area} else "kawasaki"
        address = latitude = longitude = None
    page, application = _pages(row)
    created = str(row["created_date"])
    facts = {
        "key": f"{created} {_lasting_title(name)}",
        "created": created,
        "name": name,
        "area": area,
        "address": address,
        "venue": venue,
        "latitude": latitude,
        "longitude": longitude,
        "sessions": [session.facts() for session in held],
        "status": _status(row, raw),
        "free": free,
        "fee": fee,
        "audiences": said_audiences(audiences),
        "category": category_of(name, audiences, _listed_words(row["type1"]), venue),
        "page": page,
        "application": application,
    }
    return facts | {field: None for field in ("venue", "fee") if CONTACT.search(nfkc(facts[field] or ""))}


def _lasting_title(name: str) -> str:
    plain = nfkc(name).replace("〜", "~")
    while (shorter := STATE_NOTES.sub("", plain).strip()) != plain and shorter:
        plain = shorter
    return re.sub(r"\s", "", plain)


def _registered_twice(one: Mapping[str, Any], other: Mapping[str, Any]) -> bool:
    titles = [_lasting_title(facts["name"]) for facts in (one, other)]
    labels = [re.findall("【[^】]*】", title) for title in titles]
    return (
        re.sub("【[^】]*】", "", titles[0]) == re.sub("【[^】]*】", "", titles[1])
        and (labels[0] == labels[1] or not all(labels))
        and all(one[field] == other[field] for field in ("area", "sessions"))
    )


def reduced(rows: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    events: list[dict[str, Any]] = []
    unread = 0
    homes = center_homes(rows)
    for row in rows:
        try:
            facts = event_facts(row, homes)
        except (ValueError, TypeError, KeyError, AttributeError):
            unread += 1
            continue
        if facts:
            events.append(facts)
    events.sort(key=lambda facts: (facts["created"], facts["name"], str(facts["sessions"])))
    kept: list[dict[str, Any]] = []
    keys: set[str] = set()
    for facts in events:
        if any(_registered_twice(facts, other) for other in kept):
            continue
        if facts["key"] in keys:
            facts |= {"key": f"{facts['key']} {facts['address'] or ''} {' '.join(map(str, facts['sessions'][0][:3]))}"}
        keys.add(facts["key"])
        kept.append(facts)
    listed = ({name: value for name, value in facts.items() if name != "created"} for facts in kept)
    return sorted(listed, key=lambda facts: facts["key"]), unread


def read_page(document: FetchResult, page: int) -> tuple[list[dict[str, Any]], int, int]:
    data = json.loads(document.body)
    rows, pages, total = data.get("event_data"), data.get("total_pages"), data.get("total_numbers")
    if not isinstance(rows, list) or not isinstance(pages, int) or not isinstance(total, int) or data["page"] != page:
        raise ValueError(f"かわさきイベントアプリの応答の形が違う（{page}ページ目）")
    missing = [name for name in NEEDS if any(name not in row for row in rows)]
    if missing:
        raise LookupError(f"かわさきイベントアプリの催しに、要る項目がない: {'、'.join(missing)}")
    if not rows or not 1 <= pages <= MOST_PAGES:
        raise ValueError(f"かわさきイベントアプリの催しが0件か、ページが多すぎる（{len(rows)}件、{pages}ページ）")
    return rows, pages, total


@dataclass(frozen=True)
class KawasakiEventsAdapter:
    spec: SourceSpec
    today: Callable[[], date] = japan_today

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        today = self.today()
        period = f"{API}?from={today}&to={today + timedelta(days=DAYS_AHEAD)}"
        document = fetcher.get(f"{period}&page=1")
        rows, pages, total = read_page(document, 1)
        failures = []
        for page in range(2, pages + 1):
            try:
                rows += read_page(fetcher.get(f"{period}&page={page}"), page)[0]
            except (httpx.HTTPError, ValueError, LookupError) as error:
                failures.append(FetchFailure(API, f"{page}ページ目を読めない: {error!r}"))
        if not failures and len(rows) < total:
            failures.append(FetchFailure(API, f"{total}件のうち{len(rows)}件しか返らない"))
        events, unread = reduced(rows)
        if unread:
            failures.append(FetchFailure(API, f"{unread}件の催しを読み取れない"))
        if not events:
            raise LookupError("かわさきイベントアプリに、載せる催しがない")
        return FetchedDocuments([as_json(document, API, events)], failures)

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        records = (_record(facts, context.today) for facts in json.loads(document.body))
        return [record for record in records if record.occurrences]


def _record(facts: Mapping[str, Any], today: date) -> EventRecord:
    occurrences = [
        Occurrence(starts_on=first, ends_on=last, start_time=start, end_time=end, days_known=days_known)
        for first, last, start, end, days_known in facts["sessions"]
    ]
    return EventRecord(
        external_key=facts["key"],
        source_url=facts["page"] if facts["page"] and _is_official(facts["page"]) else ABOUT,
        name=facts["name"],
        city_slug=facts["area"],
        category_slug=facts["category"],
        address=facts["address"],
        venue_name=facts["venue"],
        latitude=facts["latitude"],
        longitude=facts["longitude"],
        occurrences=[occurrence for occurrence in occurrences if occurrence.ends_on >= today],
        event_status=facts["status"],
        is_free=facts["free"],
        fee_text=facts["fee"],
        audiences=facts["audiences"],
        official_url=facts["page"],
        application_url=facts["application"],
    )


def _is_official(url: str) -> bool:
    return (urlsplit(url).hostname or "").endswith((".city.kawasaki.jp", ".lg.jp", ".go.jp", ".pref.kanagawa.jp"))


KAWASAKI_EVENTS = KawasakiEventsAdapter(
    spec=SourceSpec(
        slug="kawasaki-events",
        name="川崎市「かわさきイベントアプリ」",
        url=ABOUT,
        fetch_method="json",
        license="CC BY 2.1 JP",
        attribution="川崎市「かわさきイベントアプリ」（CC BY 2.1 JP）を加工して作成",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=1),
        open_data=True,
        notes="今日から1年先までの催しをAPIで読む。説明文、主催者、連絡先は使わず、保存もしない。募集、市外とオンラインの催しは載せない。毎日続く日付が時間の補足と合わないときは、補足の曜日と日付で直し、読み切れなければ「期間」とする",
    )
)
