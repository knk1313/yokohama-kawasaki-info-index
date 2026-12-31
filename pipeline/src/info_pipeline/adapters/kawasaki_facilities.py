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
    category_of,
    cell,
    full_width_brackets,
    is_park,
    keyed,
    position,
    read_table,
    web_page,
)
from info_pipeline.adapters.standard_hours import hours_and_closed
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.records import PlaceRecord, Record
from info_pipeline.texts import clean_address, tidy_text

PAGE = "https://www.city.kawasaki.jp/170/page/0000116229.html"
CSV_URL = "https://www.city.kawasaki.jp/170/cmsfiles/contents/0000116/116229/141305_public_facility.csv"
PARKS_URL = f"{CSV_URL}#parks"
NEEDS = ("ID", "名称", "所在地_連結表記", "緯度", "経度", "開始時間", "終了時間", "利用可能時間特記事項", "URL")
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


def facility_facts(rows: Sequence[tuple[str, Row]]) -> list[dict[str, Any]]:
    facts = []
    for key, row in rows:
        name, area = tidy_text(cell(row, "名称")), area_of(cell(row, "所在地_連結表記"))
        category = category_of(name, CATEGORIES)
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
