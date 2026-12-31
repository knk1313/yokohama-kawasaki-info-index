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
    read_table,
    web_page,
)
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.records import AmenityValue, PlaceRecord, Record
from info_pipeline.texts import clean_address, nfkc, one_line, tidy_closed, tidy_hours, tidy_text

PAGE = "https://www.pref.kanagawa.jp/docs/b8k/cnt/f536260/index.html"
FILE = "140007_park"
PLAY = {
    "スプリング遊具・スイング遊具": "スプリング遊具",
    "複合遊具": "複合遊具",
    "ブランコ": "ブランコ",
    "すべり台": "すべり台",
    "ジャングルジム": "ジャングルジム",
    "鉄棒": "鉄棒",
    "シーソー": "シーソー",
    "ターザンロープ": "ターザンロープ",
    "ローラースライダー": "ローラースライダー",
    "ふわふわドーム": "ふわふわドーム",
}
SANDBOX = "砂場"
PARKING = ("無料駐車場", "有料駐車場")
OTHERS = ("芝生広場", "水遊び", "トイレ")
NEEDS = ("ID", "名称", "所在地", *PLAY, SANDBOX, *OTHERS, *PARKING, "開園時間", "休園日", "関連リンク")
LONGEST_TEXT = 80
_CLOCK = r"(?:午前|午後)\d{1,2}時(?:\d{1,2}分|半)?"
_UNSURE = re.compile(r"その他各施設により異なる")


def known(row: Row, *columns: str) -> AmenityValue | None:
    values = [nfkc(cell(row, column)) for column in columns]
    if "1" in values:
        return "yes"
    return "no" if all(value == "0" for value in values) else None


def _short(text: str | None) -> str | None:
    return text if text and len(text) <= LONGEST_TEXT else None


def _labelled(text: str) -> str:
    plain = _UNSURE.sub("", one_line(nfkc(text))).strip("。 ")
    return re.sub(r"(?<=[^\s。・])\s*(?=(?:パークセンター|管理事務所|ビジターセンター)[^:]*:)", "。", plain)


def park_hours(text: str) -> str | None:
    plain = re.sub(r"(?<=[時分半])\s*(?=\d{1,2}(?:[~〜]\d{1,2})?月)", "、", _labelled(text).removeprefix("公園:"))
    seasons = re.sub(r"月、(?=\d{1,2}[~〜]?\d*月/)", "月・", plain)
    seasons = re.sub(r"(\d)[~〜](?=\d{1,2}月)", r"\1〜", seasons).replace("/", "は")
    hours = tidy_hours(re.sub(rf":(?={_CLOCK})", "は", seasons)) or ""
    return _short(re.sub(r"\s*(?:（(?:最終)?入園は(\d+:\d{2})）|※最終入園は(\d+:\d{2}))", _last_entry, hours) or None)


def _last_entry(match: re.Match[str]) -> str:
    return f"（入園は{match[1] or match[2]}まで）"


def park_closed(text: str) -> str | None:
    plain = _labelled(text)
    if "。" not in plain:
        plain = plain.removeprefix("公園:")
    return _short(tidy_closed(re.sub(r"(?:但し|ただし)、?", "ただし", plain.replace(":", "は"))))


def park_facts(body: bytes) -> list[dict[str, Any]]:
    facts = []
    for key, row in keyed(read_table(body, NEEDS)):
        area = area_of(cell(row, "所在地"))
        name = tidy_text(cell(row, "名称"))
        if area is None or not name:
            continue
        amenities = {
            "playground": known(row, *PLAY),
            "sandbox": known(row, SANDBOX),
            "parking": known(row, *PARKING),
        }
        named = [*PLAY.items(), (SANDBOX, SANDBOX), *((other, other) for other in OTHERS)]
        facts.append(
            {
                "id": key,
                "name": name,
                "area": area,
                "address": clean_address(cell(row, "所在地")),
                "hours": park_hours(cell(row, "開園時間")),
                "closed": park_closed(cell(row, "休園日")),
                "url": web_page(cell(row, "関連リンク")),
                "amenities": {key: value for key, value in amenities.items() if value},
                "has": [word for column, word in named if known(row, column) == "yes"],
            }
        )
    if not facts:
        raise LookupError(f"公園のCSVに、{COVERED}の行がない")
    return facts


def read_parks(fetcher: PoliteFetcher) -> FetchResult:
    page = fetcher.get(PAGE).body.decode("utf-8", "replace")
    document = fetcher.get(newest_file(page, PAGE, FILE))
    return as_json(document, PAGE, park_facts(document.body))


@dataclass(frozen=True)
class KanagawaParksAdapter:
    spec: SourceSpec

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        return [read_parks(fetcher)]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return [
            PlaceRecord(
                kind="spot",
                external_key=row["id"],
                source_url=PAGE,
                name=row["name"],
                city_slug=row["area"],
                category_slug="park",
                summary=f"施設：{'、'.join(row['has'])}" if row["has"] else None,
                address=row["address"],
                hours_text=row["hours"],
                closed_days_text=row["closed"],
                official_url=row["url"],
                amenities=row["amenities"],
            )
            for row in json.loads(document.body)
        ]


KANAGAWA_PARKS = KanagawaParksAdapter(
    spec=SourceSpec(
        slug="kanagawa-parks",
        name="神奈川県「公園データ一覧」",
        url=PAGE,
        fetch_method="csv",
        license="CC BY 4.0",
        attribution="神奈川県「公園データ一覧」（CC BY 4.0）を加工して作成",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=7),
        open_data=True,
        notes=f"{COVERED}にある公園だけを使う。遊具、砂場、駐車場は、1を「ある」、0を「ない」、-と空欄を不明とする。緯度経度の列はない。CSVの名前に日付が入るので、毎回ページから探す",
    )
)
