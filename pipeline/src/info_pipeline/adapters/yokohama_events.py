import json
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, time, timedelta
from functools import reduce
from itertools import combinations, groupby
from typing import Any
from urllib.parse import urlencode, urljoin

from bs4 import NavigableString, Tag

from info_pipeline.adapters.base import (
    SITE_FACTS_LICENSE,
    ExtractContext,
    FetchedDocuments,
    FetchFailure,
    SourceSpec,
)
from info_pipeline.adapters.yokohama_schedule import Held, has_clock, held, without_hours
from info_pipeline.clock import japan_today
from info_pipeline.dedupe import normalize_name
from info_pipeline.event_categories import NOT_AN_EVENT, classify_event
from info_pipeline.event_status import status_in_title, without_status
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.municipalities import ward_slug
from info_pipeline.reconcile import HOURS_UNREAD, PAGE_READ
from info_pipeline.records import EventRecord, Occurrence, Record
from info_pipeline.texts import NOT_LISTED, event_name, fee_of, nfkc, one_line, tidy_text
from info_pipeline.web_page import read_html

Facts = dict[str, Any]

SITE = "https://cgi.city.yokohama.lg.jp/common/event2/"
DAYS_AHEAD = 90
PER_PAGE = 20
MAX_LIST_PAGES = 60
MAX_EVENT_PAGES = 640
FAILURES_BEFORE_STOPPING = 5

EVENT_LINK = re.compile(r"event_detail\.html\?(?:.*&)?id=(\d+)")
INSTITUTION_LINK = re.compile(r"institution_detail\.html\?(?:.*&)?id=(\d+)")
WARD_LINK = re.compile(r"/event2/[a-z]+/index\.html")
HITS = re.compile(r"([\d,]+)件ヒット")
SHOWN = re.compile(r"(\d+)番~(\d+)番")
FULL_DAY = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日")
HELD_ON = re.compile(r"開催(?:期間|日時?|日程)\s*:")
VENUE = re.compile(r"場所\s*:")
ELSEWHERE = re.compile(r"\(\s*市外")
NOT_FOR_VISITORS = re.compile(
    r"休室|閉館|閉室|(?:献品|ボランティア|スタッフ|出店者?|作品|会員|部員)の?募集|定期教室\s*参加者\s*大?募集"
)
CONTACT = re.compile(
    r"[\w.+-]+@[\w-]+\.\w|(?<!\d)0\d{1,4}[-‐ー(（]\d{1,4}[-‐ー)）]\d{3,4}(?!\d)|(?<!\d)0\d{9,10}(?!\d)"
)

LABELS = frozenset(
    {
        "サブタイトル",
        "日程",
        "日程詳細",
        "開催時刻",
        "場所/窓口",
        "場所詳細",
        "対象者層",
        "参加条件",
        "費用負担",
        "HPの申込みフォーム",
    }
)

WHO = re.compile("歳|年生|学生|高生|乳児|幼児|未就学|在住|在勤|在学|成人|大人|どなた|親子|保護者|シニア|初心者")
NOT_WHO = re.compile("キャンセル|申込|申し込|予約|返金|同伴|付き?添|当日|持ち物|※")
EVERYONE = {"乳幼児", "こども・青少年", "一般", "シニア"}

MUSIC = re.compile("玉すだれ|ヴォイス|ボイス|ボイト|ギャラリー")
CLASSES = re.compile(
    "作り|作ろう|つくろう|作って|硬筆|己書|パン(?!フ|ダ)|チーズ|歴史|ブローチ|テラリウム|デコパージュ|炭焼き|仏教|宿場|"
    "江戸時代|星座|english|chat",
    re.IGNORECASE,
)


def local_category(name: str) -> str | None:
    text = nfkc(name)
    if MUSIC.search(text):
        return "music-culture"
    return "exhibition-workshop" if CLASSES.search(text) else None


@dataclass(frozen=True)
class Listed:
    id: str
    name: str
    institution: str | None
    venue: str | None
    ward: str | None
    span: tuple[date, date] | None
    outside: bool = False

    @property
    def url(self) -> str:
        return f"{SITE}event_detail.html?id={self.id}"


@dataclass(frozen=True)
class ListPage:
    total: int
    until: int
    entries: list[Listed]


def list_url(after: date, before: date | None, offset: int) -> str:
    query = {
        "txt": "",
        "canparticipate": "",
        "railway_id": "",
        "term_after": after.isoformat(),
        "term_before": before.isoformat() if before else "",
        "term_is_application": 0,
        "selectiongroups": "",
        "num": PER_PAGE,
        "pos": offset,
    }
    return f"{SITE}event_list.html?{urlencode(query)}"


def _entry(event_id: str, parts: list[tuple[str, str, str]]) -> Listed:
    name = next(
        (text for kind, value, text in parts if kind == "a" and EVENT_LINK.search(value) and text),
        "",
    )
    institution = ward = None
    venue = None
    before_ward = ""
    for kind, value, text in parts:
        if kind == "a" and institution is None and ward is None and (found := INSTITUTION_LINK.search(value)):
            institution, venue = found[1], text
        elif kind == "a" and ward is None and WARD_LINK.search(value):
            ward = text
        elif kind == "text" and ward is None:
            before_ward += text
    said = one_line(nfkc(before_ward))
    outside = ward is None and bool(ELSEWHERE.search(said))
    *_, tail = HELD_ON.split(said)
    when, *where = VENUE.split(tail)
    if venue is None and where:
        venue = re.sub(r"\s*\([^(]*$", "", re.split(r"\s*\(\s*(?:市外|全市)", where[-1])[0]).strip() or None
    days = [date(int(y), int(m), int(d)) for y, m, d in FULL_DAY.findall(when.split("参加募集期間")[0])]
    return Listed(
        id=event_id,
        name=name,
        institution=institution,
        venue=venue,
        ward=ward,
        span=(days[0], days[-1]) if HELD_ON.search(said) and len(days) in (1, 2) else None,
        outside=outside,
    )


def read_list(html: bytes) -> ListPage:
    soup = read_html(html)
    for tag in soup(["script", "style", "noscript", "option"]):
        tag.decompose()
    text = nfkc(soup.get_text(" "))
    hits = HITS.search(text)
    if hits is None:
        raise ValueError("件数の表示が見つからない（イベント一覧の形が変わった）")
    total = int(hits[1].replace(",", ""))
    order: list[str] = []
    parts: dict[str, list[tuple[str, str, str]]] = {}
    current: str | None = None
    for node in (soup.body or soup).descendants:
        if isinstance(node, Tag) and node.name == "a":
            href = str(node.get("href") or "")
            if found := EVENT_LINK.search(href):
                current = found[1]
                if current not in parts:
                    order.append(current)
                    parts[current] = []
            if current:
                parts[current].append(("a", href, one_line(node.get_text(" "))))
        elif current and type(node) is NavigableString:
            inside = node.find_parent("a")
            if inside is None or not INSTITUTION_LINK.search(str(inside.get("href") or "")):
                parts[current].append(("text", "", str(node)))
    entries = [_entry(event_id, parts[event_id]) for event_id in order]
    if total and not entries:
        raise ValueError("イベントのリンクが1件も見つからない（イベント一覧の形が変わった）")
    if entries and not any(entry.name and (entry.ward or entry.outside) for entry in entries):
        raise ValueError("イベントの名前か区が読めない（イベント一覧の形が変わった）")
    shown = SHOWN.search(text)
    return ListPage(total=total, until=int(shown[2]) if shown else 0, entries=entries)


def walk_list(
    fetcher: PoliteFetcher, after: date, before: date | None, max_pages: int = MAX_LIST_PAGES
) -> tuple[list[Listed], list[FetchFailure]]:
    entries: dict[str, Listed] = {}
    failures: list[FetchFailure] = []
    offset, total, in_a_row = 0, None, 0
    for _ in range(max_pages):
        url = list_url(after, before, offset)
        try:
            page = read_list(fetcher.get(url).body)
        except Exception as error:
            if total is None:
                raise
            failures.append(FetchFailure(url, repr(error)))
            in_a_row += 1
            if in_a_row == FAILURES_BEFORE_STOPPING:
                return list(entries.values()), failures
            offset += PER_PAGE
        else:
            in_a_row = 0
            total = page.total
            for entry in page.entries:
                entries.setdefault(entry.id, entry)
            offset = page.until if page.until > offset else offset + PER_PAGE
        if offset >= total:
            return list(entries.values()), failures
    failures.append(FetchFailure(list_url(after, before, offset), f"{max_pages}ページで止めた。{total}件ある"))
    return list(entries.values()), failures


def cell_text(cell: Tag) -> str:
    text = ""
    for node in cell.descendants:
        if type(node) is NavigableString:
            text += re.sub(r"\s+", " ", str(node))
        elif isinstance(node, Tag) and node.name in ("br", "p", "div", "li", "tr", "dt", "dd"):
            text += "\n"
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def labelled(html: bytes, labels: frozenset[str], known: str | None = None) -> dict[str, str]:
    soup = read_html(html)
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    rows: dict[str, list[str]] = {}
    label = ""
    for head in soup.find_all(["th", "td", "dt"]):
        if head.find("table"):
            continue
        said = re.sub(r"\s", "", nfkc(head.get_text()))
        begins_a_row = head.name == "dt" or head.find_previous_sibling(["th", "td"]) is None
        if said in labels:
            label = said
        elif said or not begins_a_row:
            label = "" if begins_a_row else label
            continue
        if not label:
            continue
        for sibling in head.find_next_siblings():
            if sibling.name not in ("td", "dd"):
                break
            if value := cell_text(sibling):
                rows.setdefault(label, []).append(value)
            if sibling.name == "td":
                break
    if not rows or (known and known not in rows):
        heads = [re.sub(r"\s", "", nfkc(head.get_text()))[:20] for head in soup.find_all(["th", "td", "dt"], limit=12)]
        title = one_line(soup.title.get_text()) if soup.title else ""
        raise ValueError(
            f"「{known or '、'.join(sorted(labels))}」の欄が見つからない（ページの形が変わった）。"
            f"題名「{title}」、見出し {heads}、{len(html)}バイト"
        )
    return {name: "\n".join(values) for name, values in rows.items()}


def _audiences(layers: str, condition: str) -> list[str]:
    said = tidy_text(condition)
    if 0 < len(said) <= 40 and WHO.search(said) and not NOT_WHO.search(said):
        return [said]
    named = [name for name in re.split(r"[\s　]+", layers) if name]
    return ["どなたでも"] if set(named) >= EVERYONE else named


def venue_text(raw: str | None) -> str | None:
    text = tidy_text(raw or "").replace("コミニュティ", "コミュニティ")
    return re.sub(r"“(.+?)”", r"「\1」", text) or None


def _title(raw: str, first: date) -> tuple[str, str | None]:
    marked = event_name(re.sub(rf"\s?(?<!\d){first:%y%m}(?!\d)\s?", " ", raw))
    name = without_status(marked)
    return (marked if name == marked else event_name(name)), status_in_title(marked)


def _without_contact(text: str | None) -> str | None:
    return None if text is None or CONTACT.search(nfkc(text)) else text


def _clock_text(value: time | None) -> str | None:
    return f"{value:%H:%M}" if value else None


def not_an_event(name: str) -> bool:
    text = event_name(name)
    return bool(NOT_AN_EVENT.search(nfkc(text)) or NOT_LISTED.search(text) or NOT_FOR_VISITORS.search(nfkc(name)))


def page_facts(entry: Listed, html: bytes) -> Facts | None:
    rows = labelled(html, LABELS, "日程")
    if NOT_FOR_VISITORS.search(rows.get("サブタイトル", "")):
        return None
    note = rows.get("日程詳細", "")
    days = held(rows["日程"], rows.get("開催時刻", ""), note, entry.span)
    name, status = _title(entry.name, days[0].starts_on)
    free, fee = fee_of(name, rows.get("費用負担", ""))
    form = re.search(r"https?://[\w./?=&%#~:+-]+", rows.get("HPの申込みフォーム", ""))
    return {
        "id": entry.id,
        "name": name,
        "status": status,
        "venue": _without_contact(venue_text(entry.venue or rows.get("場所/窓口") or rows.get("場所詳細"))),
        "ward": entry.ward,
        "held": [
            [
                day.starts_on.isoformat(),
                day.ends_on.isoformat(),
                _clock_text(day.start),
                _clock_text(day.end),
                day.days_known,
            ]
            for day in days
        ],
        "hours_unread": all(day.days_known for day in days)
        and without_hours(days)
        and has_clock(f"{rows.get('開催時刻', '')}\n{note}"),
        "free": free,
        "fee": _without_contact(fee),
        "audiences": _audiences(rows.get("対象者層", ""), rows.get("参加条件", "")),
        "form": form[0] if form else None,
    }


def _hours(facts: Mapping[str, Any]) -> list[Any]:
    return [day[2:4] for day in facts["held"]]


def _with_the_facts_of(kept: Facts, other: Facts) -> Facts | None:
    timed = [facts for facts in (kept, other) if any(any(day) for day in _hours(facts))]
    if kept["status"] != other["status"] or (timed and (kept["hours_unread"] or other["hours_unread"])):
        return None
    if len(timed) == 2 and _hours(kept) != _hours(other):
        return None
    filled = {
        **kept,
        "held": (timed or [kept])[0]["held"],
        "hours_unread": kept["hours_unread"] or other["hours_unread"],
    }
    for fields in (("free", "fee"), ("audiences",), ("form",)):
        ours, theirs = [kept[field] for field in fields], [other[field] for field in fields]
        if ours == theirs or theirs in ([None, None], [[]], [None]):
            continue
        if ours not in ([None, None], [[]], [None]):
            return None
        filled.update(zip(fields, theirs, strict=True))
    return filled


def _registered_as(facts: Mapping[str, Any]) -> tuple[Any, ...]:
    days = tuple((begin, end, known) for begin, end, _, _, known in facts["held"])
    return normalize_name(facts["name"]), normalize_name(facts["venue"] or ""), facts["ward"] or "", days


def one_of_each(events: Collection[Facts]) -> list[Facts]:
    in_order = sorted(events, key=lambda facts: (_registered_as(facts), int(facts["id"])))
    kept: list[Facts] = []
    for _, group in groupby(in_order, _registered_as):
        alike = list(group)
        if all(_with_the_facts_of(one, other) for one, other in combinations(alike, 2)):
            kept.append(reduce(lambda one, other: _with_the_facts_of(one, other) or one, alike))
            continue
        said = {json.dumps({**facts, "id": None, "name": None, "venue": None}): facts for facts in reversed(alike)}
        kept += said.values()
    return kept


def _may_be_a_double_of(entry: Listed, other: Listed) -> bool:
    named = [(normalize_name(event_name(each.name)), normalize_name(each.venue or "")) for each in (entry, other)]
    return named[0] == named[1] and (entry.span == other.span or None in (entry.span, other.span))


def as_document(url: str, facts: Mapping[str, Any], status: int = 200) -> FetchResult:
    body = json.dumps(facts, ensure_ascii=False, sort_keys=True).encode()
    return FetchResult(url=url, status=status, content_type="application/json", body=body)


def read_event(document: FetchResult, today: date) -> EventRecord | None:
    facts = json.loads(document.body)
    occurrences = []
    for begin, end, start, until, days_known in facts["held"]:
        day = Held(date.fromisoformat(begin), date.fromisoformat(end))
        if day.ends_on >= today:
            occurrences.append(
                Occurrence(
                    starts_on=day.starts_on,
                    ends_on=day.ends_on,
                    start_time=time.fromisoformat(start) if start else None,
                    end_time=time.fromisoformat(until) if until else None,
                    days_known=days_known,
                )
            )
    if not occurrences:
        return None
    name, audiences = facts["name"], facts["audiences"]
    return EventRecord(
        external_key=facts["id"],
        source_url=document.url,
        official_url=document.url,
        name=name,
        event_status=facts["status"] or "unknown",
        city_slug=ward_slug("yokohama", facts["ward"]) or "yokohama",
        category_slug=classify_event(name, audiences) or local_category(name) or "community",
        occurrences=occurrences,
        venue_name=facts["venue"],
        is_free=facts["free"],
        fee_text=facts["fee"],
        audiences=audiences,
        application_url=facts["form"],
        flags=[PAGE_READ, HOURS_UNREAD] if facts["hours_unread"] else [PAGE_READ],
    )


@dataclass(frozen=True)
class YokohamaEventsAdapter:
    spec: SourceSpec
    today: Callable[[], date] = japan_today

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        today = self.today()
        listed, failures = walk_list(fetcher, today, today + timedelta(days=DAYS_AHEAD))
        entries = [entry for entry in listed if not entry.outside and not not_an_event(entry.name)]
        for entry in entries[MAX_EVENT_PAGES:]:
            failures.append(FetchFailure(entry.url, f"1回に読む{MAX_EVENT_PAGES}件を超えたので読まなかった"))
        read: dict[str, Facts] = {}
        unread = {entry.id: entry for entry in entries}
        in_a_row = 0
        for entry in entries[:MAX_EVENT_PAGES]:
            if in_a_row == FAILURES_BEFORE_STOPPING:
                failures.append(FetchFailure(entry.url, "続けて読めなかったので、ここから先のページは読まなかった"))
                break
            try:
                facts = page_facts(entry, fetcher.get(entry.url).body)
            except Exception as error:
                failures.append(FetchFailure(entry.url, repr(error), one_page=True))
                in_a_row += 1
                continue
            in_a_row = 0
            del unread[entry.id]
            if facts:
                read[entry.id] = facts
        by_name: dict[str, list[Listed]] = {}
        for entry in unread.values():
            by_name.setdefault(normalize_name(event_name(entry.name)), []).append(entry)
        for entry in entries:
            alike = by_name.get(normalize_name(event_name(entry.name)), []) if entry.id in read else []
            if any(_may_be_a_double_of(entry, other) for other in alike):
                del read[entry.id]
                failures.append(FetchFailure(entry.url, "同じ催しらしい登録のページが読めなかった", one_page=True))
        kept = {facts["id"]: facts for facts in one_of_each(read.values())}
        return FetchedDocuments(
            [as_document(entry.url, kept[entry.id]) for entry in entries if entry.id in kept], failures
        )

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        record = read_event(document, context.today)
        return [record] if record else []


YOKOHAMA_EVENTS = YokohamaEventsAdapter(
    spec=SourceSpec(
        slug="yokohama-events",
        name="横浜市「市民利用施設等イベント情報」",
        url=urljoin(SITE, "index.html"),
        fetch_method="html",
        license=SITE_FACTS_LICENSE,
        attribution="横浜市「市民利用施設等イベント情報」",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=1),
        open_data=False,
        notes=(
            f"今日から{DAYS_AHEAD}日先までの催しを、一覧と1件ずつのページから読む。"
            "名前、日時、会場、費用、対象、申込みフォームのURLだけを使い、あらましの文、担当者、電話番号は保存しない"
        ),
    )
)
