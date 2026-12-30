import json
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from info_pipeline.adapters.base import ExtractContext, SourceSpec
from info_pipeline.adapters.standard_facilities import (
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

SITE = "https://www.city.yokohama.lg.jp"
PLAYROOMS_PAGE = f"{SITE}/kurashi/kyodo-manabi/chiikishisetsu/playroom.html"
HIROBA_PAGE = f"{SITE}/kosodate-kyoiku/kosodateshien/asobiba/tsudoi/tsudoinohiroba.html"
ANY_FILE = r"\d+"
PLAYROOM_NEEDS = (
    "ID",
    "名称",
    "所在地_連結表記",
    "緯度",
    "経度",
    "定休日",
    "定休日詳細",
    "開始時間",
    "終了時間",
    "利用可能時間特記事項",
    "料金（基本）",
    "交通アクセス",
    "駐車場あり（1＝有、0＝無）",
    "食事持ち込みOK（1＝OK、0＝NG）",
    "URL",
)
HIROBA_NEEDS = ("名称", "所在地_連結表記", "緯度", "経度")
SUNDAYS = re.compile(
    r"(土(?:曜日?)?[・、]?)?日(?:曜日?)?[・、]?祝(?:日)?は\s*(\d{1,2}:\d{2})\s*[~〜]\s*(\d{1,2}:\d{2})"
)
YEAR_END = re.compile(r"(\d+月\d+日)\s*[~〜]\s*(\d+月\d+日)")

Position = tuple[float | None, float | None]


def positions(rows: Sequence[Row]) -> list[Position]:
    places: dict[Position, set[str]] = {}
    found = [position(cell(row, "緯度"), cell(row, "経度")) for row in rows]
    for point, row in zip(found, rows, strict=True):
        places.setdefault(point, set()).add(clean_address(cell(row, "所在地_連結表記")))
    return [point if len(places[point]) == 1 else (None, None) for point in found]


def playroom_hours(row: Row) -> str | None:
    opens, closes = nfkc(cell(row, "開始時間")), nfkc(cell(row, "終了時間"))
    if not (opens and closes):
        return None
    usual = f"{opens.removeprefix('0')}〜{closes}"
    sunday = SUNDAYS.search(nfkc(cell(row, "利用可能時間特記事項")))
    if sunday is None:
        return usual
    days, others = ("平日", "土・日・祝日") if sunday[1] else ("月〜土", "日・祝日")
    return f"{days} {usual}、{others} {sunday[2]}〜{sunday[3]}"


def playroom_closed(row: Row) -> str | None:
    said = nfkc(cell(row, "定休日")).removeprefix("基本")
    irregular = "例外" in said
    regular = tidy_closed(re.sub(r"\([^()]*例外[^()]*\)", "", said))
    year_end = YEAR_END.search(nfkc(cell(row, "定休日詳細")))
    closed = "、".join(
        part for part in (regular, f"年末年始（{year_end[1]}〜{year_end[2]}）" if year_end else None) if part
    )
    return (f"{closed}。変わる月もある" if irregular else closed) or None


def playroom_facts(body: bytes) -> list[dict[str, Any]]:
    rows = keyed(read_table(body, PLAYROOM_NEEDS))
    facts = []
    for (key, row), (latitude, longitude) in zip(rows, positions([row for _, row in rows]), strict=True):
        name, area = (
            tidy_text(cell(row, "名称")).removeprefix("横浜市"),
            area_of(cell(row, "所在地_連結表記")),
        )
        if not name or area is None:
            continue
        facts.append(
            {
                "id": key,
                "name": name,
                "area": area,
                "address": clean_address(cell(row, "所在地_連結表記")),
                "latitude": latitude,
                "longitude": longitude,
                "hours": playroom_hours(row),
                "closed": playroom_closed(row),
                "fee": one_line(cell(row, "料金（基本）")) or None,
                "access": tidy_text(cell(row, "交通アクセス")) or None,
                "url": web_page(cell(row, "URL")),
                "parking": cell(row, "駐車場あり（1＝有、0＝無）"),
                "eating": yes(cell(row, "食事持ち込みOK（1＝OK、0＝NG）")),
            }
        )
    if not facts:
        raise LookupError("プレイルームのCSVに、読める行がない")
    return facts


def hiroba_facts(body: bytes) -> list[dict[str, Any]]:
    rows = read_table(body, HIROBA_NEEDS)
    names = Counter(cell(row, "名称") for row in rows)
    facts = []
    for row, (latitude, longitude) in zip(rows, positions(rows), strict=True):
        name, area = one_line(cell(row, "名称")), area_of(cell(row, "所在地_連結表記"))
        if not name or area is None:
            continue
        address = clean_address(cell(row, "所在地_連結表記"))
        facts.append(
            {
                "id": name if names[cell(row, "名称")] == 1 else f"{name} {address}",
                "name": tidy_text(name),
                "area": area,
                "address": address,
                "latitude": latitude,
                "longitude": longitude,
            }
        )
    if not facts:
        raise LookupError("つどいの広場のCSVに、読める行がない")
    return facts


def newest_table(fetcher: PoliteFetcher, page: str) -> FetchResult:
    html = fetcher.get(page).body.decode("utf-8", "replace")
    return fetcher.get(newest_file(html, page, ANY_FILE))


@dataclass(frozen=True)
class YokohamaPlayroomsAdapter:
    spec: SourceSpec

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        table = newest_table(fetcher, PLAYROOMS_PAGE)
        return [as_json(table, PLAYROOMS_PAGE, playroom_facts(table.body))]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [
            PlaceRecord(
                kind="facility",
                external_key=row["id"],
                source_url=PLAYROOMS_PAGE,
                name=row["name"],
                city_slug=row["area"],
                category_slug="community-center",
                address=row["address"],
                latitude=row["latitude"],
                longitude=row["longitude"],
                hours_text=row["hours"],
                closed_days_text=row["closed"],
                fee_text=row["fee"],
                access_text=row["access"],
                official_url=row["url"],
                amenities={
                    **({"parking": "yes" if yes(row["parking"]) else "no"} if row["parking"] in ("0", "1") else {}),
                    **({"food_allowed": "yes"} if row["eating"] else {}),
                },
            )
            for row in json.loads(document.body)
        ]


@dataclass(frozen=True)
class YokohamaHirobaAdapter:
    spec: SourceSpec

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        table = newest_table(fetcher, HIROBA_PAGE)
        return [as_json(table, HIROBA_PAGE, hiroba_facts(table.body))]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [
            PlaceRecord(
                kind="facility",
                external_key=row["id"],
                source_url=HIROBA_PAGE,
                name=row["name"],
                city_slug=row["area"],
                category_slug="childcare",
                address=row["address"],
                latitude=row["latitude"],
                longitude=row["longitude"],
            )
            for row in json.loads(document.body)
        ]


def _open_data(slug: str, name: str, url: str, notes: str) -> SourceSpec:
    return SourceSpec(
        slug=slug,
        name=f"横浜市「{name}」",
        url=url,
        fetch_method="csv",
        license="CC BY 4.0",
        attribution=f"横浜市「{name}」（CC BY 4.0）を加工して作成",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=7),
        open_data=True,
        notes=notes,
    )


YOKOHAMA_PLAYROOMS = YokohamaPlayroomsAdapter(
    spec=_open_data(
        "yokohama-playrooms",
        "地区センターのプレイルーム",
        PLAYROOMS_PAGE,
        "プレイルームのある地区センターの名前、住所、位置、時間、休館日、駐車場、サイトを使う。説明の文、電話番号、団体名は使わない",
    )
)
YOKOHAMA_HIROBA = YokohamaHirobaAdapter(
    spec=_open_data(
        "yokohama-hiroba",
        "親と子のつどいの広場",
        HIROBA_PAGE,
        "名前、住所、位置を使う。範囲の外の位置と、住所の違う場所に同じ値が入っている位置は使わない",
    )
)
