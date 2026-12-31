import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from info_pipeline.adapters.base import ExtractContext, SourceSpec
from info_pipeline.adapters.standard_facilities import (
    COVERED,
    Row,
    area_of,
    as_json,
    cell,
    keyed,
    newest_file,
    position,
    read_table,
    web_page,
)
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.records import PlaceRecord, Record
from info_pipeline.texts import clean_address, nfkc, one_line, tidy_closed, tidy_text, yes

PAGE = "https://www.pref.kanagawa.jp/docs/b8k/cnt/f537652/index.html"
FILE = "140007_public_facility_library"
NEEDS = ("ID", "名称", "所在地", "利用可能曜日", "開始時間", "終了時間", "利用可能日時特記事項", "飲食スペース", "URL")
WEEK = "月火水木金土日"
LONGEST_NOTE = 60
_SPAN = re.compile(r"(\d{1,2}:\d{2})\s*[~〜\-]\s*(\d{1,2}:\d{2})")
_ONE_DATE = re.compile(r"\d{1,2}月\d{1,2}日")
_DAYS_SAID = re.compile(rf"(?:[{WEEK}](?:曜日?)?|平日|祝(?:\(休\))?日?|休日|[・、\s])*は?\s*")


def _clock(text: str) -> str:
    found = re.match(r"0?(\d{1,2}):(\d{2})", nfkc(text))
    return f"{found[1]}:{found[2]}" if found else ""


def _days(days: str) -> str:
    if days == "月火水木金":
        return "平日"
    joined = len(days) > 2 and days in WEEK
    return f"{days[0]}〜{days[-1]}" if joined else "・".join(days)


def _named_days(label: str) -> list[str]:
    plain = re.sub(r"\(休\)|曜日?|(?<=祝)日|は|\s", "", label).replace("平日", "月火水木金").replace("休日", "祝")
    return [day for day in dict.fromkeys(plain) if day in f"{WEEK}祝"]


def _groups(note: str) -> list[tuple[list[str], list[str], str]] | None:
    groups = []
    at = 0
    for span in _SPAN.finditer(note):
        label = note[at : span.start()].strip("、。 ")
        at = span.end()
        dates, days = _ONE_DATE.findall(label), _ONE_DATE.sub("", label)
        if not _DAYS_SAID.fullmatch(days) or not (dates or _named_days(days)):
            return None
        groups.append((_named_days(days), dates, f"{_clock(span[1])}〜{_clock(span[2])}"))
    return None if note[at:].strip("、。 ") else groups


def _group_text(days: Sequence[str]) -> str:
    plain = "".join(day for day in days if day != "祝")
    ordered = "".join(day for day in WEEK if day in plain)
    return _days(ordered) if "祝" not in days and ordered in WEEK else "・".join([*plain, *(["祝日"] * ("祝" in days))])


def library_hours(row: Row) -> str | None:
    opens, closes = _clock(cell(row, "開始時間")), _clock(cell(row, "終了時間"))
    note = one_line(nfkc(cell(row, "利用可能日時特記事項"))).replace("正午", "12:00")
    note = re.split(r"定期休館日:|休館日", note)[0].strip("、。 ")
    if not (opens and closes):
        return None
    usual = f"{opens}〜{closes}"
    groups = _groups(note)
    if groups is None:
        return tidy_text(f"{usual}（{note}）") if len(note) <= LONGEST_NOTE else None
    others = [(days, span) for days, _, span in groups if days and span != usual]
    named = [day for days, _ in others for day in days]
    rest = [day for day in WEEK if day in (cell(row, "利用可能曜日") or WEEK) and day not in named]
    dated = [(dates, span) for _, dates, span in groups if dates and (span != usual or others)]
    parts = [f"{_group_text(rest)} {usual}"] if rest else []
    parts += [f"{_group_text(days)} {span}" for days, span in others]
    plain = "、".join(parts) if others else usual
    return f"{plain}（{'。'.join(f'{day}は{span}' for days, span in dated for day in days)}）" if dated else plain


def library_closed(row: Row) -> str | None:
    note = one_line(nfkc(cell(row, "利用可能日時特記事項")))
    if "定期休館日:" not in note:
        return None
    closed = tidy_closed(note.split("定期休館日:")[1]) or ""
    if "12月28日" in note and "1月4日正午" in note:
        closed = closed.replace("年末年始", "年末年始（12月29日〜1月3日）")
    return closed.replace("（祝日は除く）", "（祝日の場合は開館）") or None


def library_facts(body: bytes) -> list[dict[str, Any]]:
    facts = []
    for key, row in keyed(read_table(body, NEEDS)):
        area = area_of(cell(row, "所在地"))
        name = tidy_text(cell(row, "名称"))
        if area is None or not name:
            continue
        latitude, longitude = position(cell(row, "緯度"), cell(row, "経度"))
        facts.append(
            {
                "id": key,
                "name": name,
                "area": area,
                "address": clean_address(cell(row, "所在地")),
                "hours": library_hours(row),
                "closed": library_closed(row),
                "url": web_page(cell(row, "URL")),
                "eating": yes(cell(row, "飲食スペース")),
                "latitude": latitude,
                "longitude": longitude,
            }
        )
    if not facts:
        raise LookupError(f"図書館のCSVに、{COVERED}の行がない")
    return facts


@dataclass(frozen=True)
class KanagawaLibrariesAdapter:
    spec: SourceSpec

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        page = fetcher.get(PAGE).body.decode("utf-8", "replace")
        document = fetcher.get(newest_file(page, PAGE, FILE))
        return [as_json(document, PAGE, library_facts(document.body))]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [
            PlaceRecord(
                kind="facility",
                external_key=row["id"],
                source_url=PAGE,
                name=row["name"],
                city_slug=row["area"],
                category_slug="library",
                address=row["address"],
                latitude=row["latitude"],
                longitude=row["longitude"],
                hours_text=row["hours"],
                closed_days_text=row["closed"],
                official_url=row["url"],
                amenities={"food_allowed": "yes"} if row["eating"] else {},
            )
            for row in json.loads(document.body)
        ]


KANAGAWA_LIBRARIES = KanagawaLibrariesAdapter(
    spec=SourceSpec(
        slug="kanagawa-libraries",
        name="神奈川県「公立図書館等データ」",
        url=PAGE,
        fetch_method="csv",
        license="CC BY 4.0",
        attribution="神奈川県「公立図書館等データ」（CC BY 4.0）を加工して作成",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=7),
        open_data=True,
        notes=f"{COVERED}にある図書館だけを使う。CSVの名前に日付が入るので、毎回ページから探す。電話番号は使わない",
    )
)
