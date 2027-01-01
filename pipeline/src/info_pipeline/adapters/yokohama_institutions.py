import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from urllib.parse import urljoin

import httpx

from info_pipeline.adapters.base import (
    SITE_FACTS_LICENSE,
    ExtractContext,
    FetchedDocuments,
    FetchFailure,
    SourceSpec,
)
from info_pipeline.adapters.standard_facilities import position, web_page
from info_pipeline.adapters.yokohama_events import (
    FAILURES_BEFORE_STOPPING,
    SITE,
    Facts,
    as_document,
    labelled,
    venue_text,
    walk_list,
)
from info_pipeline.adapters.yokohama_facilities import PLAYROOMS_PAGE, newest_table, playroom_facts
from info_pipeline.adapters.yokohama_wording import closed_weekdays, weekly_hours
from info_pipeline.clock import japan_today
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.municipalities import WARDS, ward_in
from info_pipeline.records import PlaceRecord, Record
from info_pipeline.texts import clean_address, nfkc, one_line, tidy_closed, tidy_hours, tidy_text
from info_pipeline.web_page import read_html

CENTRES_LIST = "https://cgi.city.yokohama.lg.jp/shimin/chikucenter/all.php"
CENTRE_LINK = re.compile(r"center\.php\?(?:.*&)?d=(c\d+)")
DAYS_BACK = 365
MAX_PAGES = 400
CENTRE = re.compile(r"[^\s()（）・「」『』]+地区センター")
FROM_ANOTHER_SOURCE = re.compile(r"図書館|公園$|親と子のつどいの広場")
NOT_A_PLACE_TO_VISIT = re.compile("役所|事務所|消防|保育園|(?:小|中|高等)学校$")
KINDS = (
    ("sports", "スポーツセンター|体育館|プール|武道館|競技場"),
    ("childcare", "子育て支援|ログハウス|児童"),
    ("culture", "民家園|文化センター|ホール|公会堂|能楽?舞?堂|能舞台|美術館|ギャラリー|考古館|資料館|記念館|劇場"),
    (
        "community-center",
        "地区センター|老人福祉センター|コミュニティ|ケアプラザ|市民活動|福祉保健活動拠点|交流センター|会館",
    ),
)
LABELS = frozenset(
    {
        "住所",
        "施設概要",
        "施設ホームページ",
        "ホームページ",
        "アクセス方法",
        "利用時間",
        "駐車場",
        "定期点検日・休館日",
    }
)
MAP = re.compile(r"[?&;]ll=(\d+\.\d+)(?:,|%2C)(\d+\.\d+)", re.IGNORECASE)
MAP_LINK = re.compile(rb"<a\b[^>]*maps\.google[^>]*>.*?</a>", re.DOTALL | re.IGNORECASE)
ANOTHER_TOWN = re.compile(r"[都道府県]|(?<!横浜)市(?!民)|[郡町村](?=.*\d)")
HOURS = re.compile(r"(?:開館|利用|開園|開所)時間\s*[:は]?\s*")
CLOSED = re.compile(r"休館|休園|休所|年末年始|第\s*[\d一二三四五][^。\n]{0,8}曜|年中無休")
TIED_TO_CLOSED = re.compile("祝日.{0,12}翌|変更")
MAY_MOVE = re.compile("^\\s*(?:ただし|但し|なお).*(?:変更|変わる)")
NOT_ITS_OWN = re.compile(
    r"(?:(?!台)[^、。,()])*(?:身障者|身体障害者|障害者|障がい者|車いす|車椅子|思いやり|近隣|近く|周辺|付近|コインパーキング|"
    r"駐輪|自転車|バイク)[^、。,()]*(?:\([^()]*\))?"
)
OUT_OF_USE = re.compile("工事|閉鎖|休止|使えません|(?:使用|利用)でき(?:ません|ない)|利用不可|使用不可")
PARKING_OF_ONE_KIND = re.compile("(?:有料|無料|一般)[^、。,()]*(?:なし|無し|ありません|ございません)")
NO_PARKING = re.compile("なし|無し|^無(?!料)|ありません|ございません")
HAS_PARKING = re.compile("あり|有り|有")
TALK = re.compile("問い?合わ?せ|電話|ご覧|予約|ホームページ|受付")
NO_AFTERNOON = re.compile(
    r"(?P<before>(?P<half>午前|午後)(?P<begin>\d{1,2})時(?:\d{1,2}分|半)?\s*(?:~|から)\s*)(?P<end>\d{1,2})時"
)


def centre_names(name: str) -> set[str]:
    return {found.removeprefix("横浜市") for found in CENTRE.findall(nfkc(name))}


def category_of(name: str) -> str:
    return next((slug for slug, words in KINDS if re.search(words, nfkc(name))), "other")


def place_name(raw: str) -> str:
    text = venue_text(raw) or ""
    return text.removeprefix("横浜市") if "地区センター" in text else text


def full_address(raw: str) -> str | None:
    return next((address for line in raw.split("\n") if (address := _address_in(line))), None)


def _address_in(line: str) -> str | None:
    text = re.sub(r"^〒?[\d\-?\s]*", "", one_line(nfkc(line))).removeprefix("神奈川県").strip()
    if any(text.replace("ヶ", "ケ").startswith(ward) for ward in WARDS["yokohama"]):
        text = f"横浜市{text}"
    address = clean_address(text)
    return address if (ward_in(address) or "").startswith("yokohama-") else None


def _afternoon(match: re.Match[str]) -> str:
    begin, end = int(match["begin"]), int(match["end"])
    later = end <= 12 and (match["half"] == "午後" and end > begin or match["half"] == "午前" and end < begin)
    return f"{match['before']}{'午後' if later else ''}{match['end']}時"


def opening_hours(text: str) -> str | None:
    dotted = re.sub(r"\s*\.{2,}\s*", " ", nfkc(text))
    said = "。".join(part for part in re.split(r"。|\n", dotted) if part.strip() and not TALK.search(part))
    said = NO_AFTERNOON.sub(_afternoon, said)
    tidied = tidy_hours(re.sub(r"\s*[~～〜]\s*", "〜", said))
    if tidied is None or not re.search(r"\d", tidied):
        return None
    value = tidied.replace("月から土", "月〜土").replace("日及び祝日", "日・祝日").replace("日、祝日", "日・祝日")
    value = re.sub(r"(?<=[土日])は(?=\d)", " ", value)
    value = weekly_hours(value)
    return value if len(value) <= 80 else None


def closed_days(text: str, today: date | None = None) -> str | None:
    parts = [part for part in re.split(r"。|\n|;", nfkc(text)) if part.strip()]
    said = "。".join(part for part in parts if not MAY_MOVE.search(part))
    moves = "。変わることもある" if any(MAY_MOVE.search(part) for part in parts) else ""
    said = re.sub(r"\((?:施設|設備)?点検日[、。]?\s*\)", "", said)
    said = re.sub(r"\((?:施設|設備)点検日、", "(", said)
    said = re.sub(r"(?<=日)から(?=\d+月)", "~", said)
    said = re.sub(r"[。:※、\s]*この日が祝日の(?:場合|時)[はの、]*(?:その)?翌日", "(祝日の場合は翌日)", said)
    tidied = re.sub(r"(?<!\d)(\d{1,2})/(\d{1,2})(?!\d)", r"\1月\2日", tidy_closed(said) or "")
    tidied = closed_weekdays(tidied, today or japan_today())
    return f"{tidied}{moves}" if 0 < len(tidied) <= 100 else None


def outline(text: str) -> tuple[str | None, str | None]:
    parts = [part.strip(" :") for part in re.split(r"[◆■●○◇★【】\n。]", nfkc(text)) if part.strip(" :")]
    hours: list[str] = []
    closed: list[str] = []
    reading = ""
    for part in parts:
        label = HOURS.search(part)
        before, *after = re.split(r"(?=休館日|休園日)", part[label.end() :] if label else "", maxsplit=1)
        if label and not CLOSED.search(part[: label.start()]) and (not before or re.search(r"\d", before)):
            reading = "hours"
            hours += [before] if before else []
            closed += after
        elif CLOSED.search(part) or (closed and reading == "closed" and TIED_TO_CLOSED.search(part)):
            reading = "closed"
            closed.append(part)
        elif reading == "hours" and re.match(r"日曜|平日|月曜|土曜|祝|午前|\d", part) and re.search(r"\d", part):
            hours.append(part)
        else:
            reading = ""
    said = re.sub(r"^休[館園]日\s*[:は]?\s*", "", "。".join(closed))
    return opening_hours("、".join(hours)) if hours else None, closed_days(said) if closed else None


def _site(html: bytes, *labels: str) -> str | None:
    soup = read_html(html)
    for head in soup.find_all(["th", "td", "dt"]):
        if re.sub(r"\s", "", nfkc(head.get_text())) not in labels:
            continue
        value = head.find_next_sibling(["td", "dd"])
        link = value.find("a", href=re.compile(r"^https?://")) if value else None
        return web_page(str(link["href"])) if link else web_page(value.get_text(" ")) if value else None
    return None


class NoAddress(ValueError):
    pass


def _no_longer_described(error: Exception) -> bool:
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code in (404, 410)
    return isinstance(error, ValueError)


def institution_url(institution: str) -> str:
    return f"{SITE}institution_detail.html?id={institution}"


def institution_facts(institution: str, name: str, html: bytes) -> Facts | None:
    rows = labelled(MAP_LINK.sub(b"", html), LABELS)
    address = full_address(rows.get("住所", ""))
    if address is None:
        if ANOTHER_TOWN.search(nfkc(rows.get("住所", ""))):
            return None
        raise NoAddress(f"住所が読めない: {name}")
    found = MAP.search(html.decode("utf-8", "replace").replace("&amp;", "&"))
    latitude, longitude = position(found[1], found[2]) if found else (None, None)
    hours, closed = outline(rows.get("施設概要", ""))
    return {
        "id": institution,
        "name": place_name(name),
        "address": address,
        "latitude": latitude,
        "longitude": longitude,
        "hours": hours,
        "closed": closed,
        "access": None,
        "parking": None,
        "url": _site(html, "施設ホームページ"),
    }


def _parking(text: str) -> str | None:
    said = NOT_ITS_OWN.sub("", one_line(nfkc(text)))
    if OUT_OF_USE.search(said) or PARKING_OF_ONE_KIND.search(said):
        return None
    spaces = [int(number) for number in re.findall(r"(\d+)\s*台", said)]
    if any(spaces):
        return "yes"
    if spaces or NO_PARKING.search(said):
        return "no"
    return "yes" if HAS_PARKING.search(said) else None


def centre_facts(centre: str, name: str, address: str, html: bytes) -> Facts:
    rows = labelled(html, LABELS)
    access = tidy_text(rows.get("アクセス方法", ""))
    said = full_address(rows.get("住所", "")) or full_address(address)
    if said is None:
        raise NoAddress(f"住所が読めない: {name}")
    return {
        "id": f"center:{centre}",
        "name": next(iter(sorted(centre_names(name))), place_name(name)),
        "address": said,
        "latitude": None,
        "longitude": None,
        "hours": opening_hours(rows.get("利用時間", "")),
        "closed": closed_days(rows.get("定期点検日・休館日", "")),
        "access": access if 0 < len(access) <= 60 else None,
        "parking": _parking(rows.get("駐車場", "")),
        "url": _site(html, "ホームページ"),
    }


@dataclass(frozen=True)
class Centre:
    id: str
    name: str
    address: str

    @property
    def url(self) -> str:
        return urljoin(CENTRES_LIST, f"center.php?d={self.id}")


def read_centres(html: bytes) -> list[Centre]:
    centres: dict[str, Centre] = {}
    for link in read_html(html).find_all("a", href=CENTRE_LINK):
        found = CENTRE_LINK.search(str(link["href"]))
        name = one_line(link.get_text(" "))
        cell = link.find_parent(["td", "th"])
        beside = cell.find_next_sibling("td") if cell else None
        if found and centre_names(name):
            centres.setdefault(found[1], Centre(found[1], name, one_line(beside.get_text(" ")) if beside else ""))
    if not centres:
        raise ValueError("地区センターのリンクが見つからない（一覧の形が変わった）")
    return list(centres.values())


@dataclass(frozen=True)
class YokohamaInstitutionsAdapter:
    spec: SourceSpec
    today: Callable[[], date] = japan_today
    known_places: Mapping[str, str] = field(default_factory=dict)

    def with_known_places(self, places: Mapping[str, str]) -> "YokohamaInstitutionsAdapter":
        return replace(self, known_places=places)

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        with_playroom = {row["name"] for row in playroom_facts(newest_table(fetcher, PLAYROOMS_PAGE).body)}
        centres = read_centres(fetcher.get(CENTRES_LIST).body)
        listed, failures = walk_list(fetcher, self.today() - timedelta(days=DAYS_BACK), None)
        reads: list[tuple[str, Callable[[bytes], Facts | None]]] = [
            (centre.url, lambda html, c=centre: centre_facts(c.id, c.name, c.address, html))
            for centre in centres
            if not centre_names(centre.name) & with_playroom
        ]
        known = {name for centre in centres for name in centre_names(centre.name)} | with_playroom
        places: dict[str, str] = {}
        for entry in listed:
            if entry.institution and entry.venue:
                places.setdefault(entry.institution, entry.venue)
        quiet = {key: name for key, name in self.known_places.items() if key.isdecimal() and key not in places}
        for institution, name in [*places.items(), *quiet.items()]:
            if centre_names(name) & known or FROM_ANOTHER_SOURCE.search(name) or NOT_A_PLACE_TO_VISIT.search(name):
                continue
            reads.append(
                (
                    institution_url(institution),
                    lambda html, i=institution, n=name: institution_facts(i, n, html),
                )
            )
        for url, _ in reads[MAX_PAGES:]:
            failures.append(FetchFailure(url, f"1回に読む{MAX_PAGES}件を超えたので読まなかった"))
        quiet_pages = {institution_url(institution) for institution in quiet}
        documents: list[FetchResult] = []
        in_a_row = 0
        for url, read in reads[:MAX_PAGES]:
            if in_a_row == FAILURES_BEFORE_STOPPING:
                failures.append(FetchFailure(url, "続けて読めなかったので、ここから先のページは読まなかった"))
                break
            try:
                page = fetcher.get(url)
                facts = read(page.body)
            except Exception as error:
                if url in quiet_pages and _no_longer_described(error):
                    continue
                failures.append(FetchFailure(url, repr(error), one_page=True))
                in_a_row = 0 if isinstance(error, NoAddress) else in_a_row + 1
                continue
            in_a_row = 0
            if facts:
                documents.append(as_document(url, facts, page.status))
        return FetchedDocuments(documents, failures)

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        facts = json.loads(document.body)
        return [
            PlaceRecord(
                kind="facility",
                external_key=facts["id"],
                source_url=document.url,
                name=facts["name"],
                city_slug=ward_in(facts["address"]),
                category_slug=category_of(facts["name"]),
                address=facts["address"],
                latitude=facts["latitude"],
                longitude=facts["longitude"],
                hours_text=facts["hours"],
                closed_days_text=facts["closed"],
                access_text=facts["access"],
                official_url=facts["url"] or document.url,
                amenities={"parking": facts["parking"]} if facts["parking"] else {},
            )
        ]


YOKOHAMA_INSTITUTIONS = YokohamaInstitutionsAdapter(
    spec=SourceSpec(
        slug="yokohama-institutions",
        name="横浜市の地区センターと市民利用施設の案内",
        url=urljoin(SITE, "index.html"),
        fetch_method="html",
        license=SITE_FACTS_LICENSE,
        attribution="横浜市「地区センター情報」「市民利用施設等イベント情報」",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=7),
        open_data=False,
        notes=(
            "地区センターは「地区センター情報」の一覧から、そのほかの施設は催しの一覧の会場から読む。"
            "一度載せた施設は、催しが一覧になくなっても、施設のページがある間は読む。"
            "プレイルームのオープンデータにある地区センターは、そちらを使うので読まない。"
            "名前、住所、位置、時間、休館日、駐車場、サイトだけを使い、電話番号と案内の文は保存しない"
        ),
    )
)
