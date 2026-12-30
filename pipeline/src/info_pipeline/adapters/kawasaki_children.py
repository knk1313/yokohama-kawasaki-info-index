import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from info_pipeline.adapters.base import (
    SITE_FACTS_LICENSE,
    ExtractContext,
    FetchedDocuments,
    FetchFailure,
    SourceSpec,
)
from info_pipeline.adapters.standard_facilities import as_json
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.municipalities import WARDS, ward_in
from info_pipeline.records import PlaceRecord, Record
from info_pipeline.texts import clean_address, nfkc, one_line, tidy_closed, tidy_hours, tidy_text
from info_pipeline.web_page import read_html

INDEX = "https://www.city.kawasaki.jp/kodomo/category/272-12-0-0-0-0-0-0-0-0.html"
KIND = "こども文化センター"
HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
NOT_SAID = "年末年始は公式サイトで確認"


def _links(html: str, page: str) -> list[tuple[str, str]]:
    found = read_html(html).find_all("a", href=True)
    return [(one_line(a.get_text(" ")), urljoin(page, str(a["href"])).split("#")[0]) for a in found]


def ward_pages(html: str) -> list[str]:
    links = _links(html, INDEX)
    pages = [url for text, url in links if re.fullmatch(rf".{{1,3}}区の{KIND}一覧", text) and "/category/" in url]
    if len(set(pages)) != len(WARDS["kawasaki"]):
        raise LookupError(f"{KIND}の区ごとのページが7つ見つからない: {INDEX}")
    return list(dict.fromkeys(pages))


def center_pages(html: str, page: str) -> dict[str, str]:
    centers = {
        url: tidy_text(re.sub(r"\s*[\[［].*$", "", text))
        for text, url in _links(html, page)
        if KIND in text and re.search(r"/page/\d+\.html$", urlsplit(url).path)
    }
    if not centers:
        raise LookupError(f"{KIND}の名前が、区のページに見つからない: {page}")
    return centers


def _under(soup: BeautifulSoup, *labels: str) -> list[str]:
    title = next((h for h in soup.find_all(HEADINGS) if nfkc(h.get_text(strip=True)) in labels), None)
    if title is None:
        return []
    lines = []
    for element in title.next_elements:
        if isinstance(element, Tag) and element.name in HEADINGS:
            break
        if type(element) is NavigableString and title not in element.parents and element.strip():
            lines.append(one_line(element))
    return lines


def center_facts(html: str, name: str) -> dict[str, Any]:
    soup = read_html(html)
    written = nfkc(" ".join(_under(soup, "所在地", "住所")))
    town = re.sub(r"^〒?\s*\d{3}\D\d{4}\s*", "", written).removeprefix("神奈川県").removeprefix("川崎市")
    address = clean_address(f"川崎市{town}")
    ward = ward_in(address)
    hours = tidy_hours("、".join(_under(soup, "開館日・時間", "開館時間", "利用時間")))
    if ward is None or not hours or not re.search(r"\d:\d", hours):
        raise ValueError(f"{name}のページから、所在地か時間を読み取れない")
    closed = tidy_closed("、".join(_under(soup, "休館日")))
    return {
        "name": name,
        "area": ward,
        "address": address,
        "hours": hours if closed else f"{hours}（{NOT_SAID}）",
        "closed": closed,
        "free": True if _under(soup, "利用料") == ["無料"] else None,
    }


@dataclass(frozen=True)
class KawasakiChildrenAdapter:
    spec: SourceSpec

    def fetch(self, fetcher: PoliteFetcher) -> Sequence[FetchResult]:
        centers: dict[str, str] = {}
        documents: list[FetchResult] = []
        failures: list[FetchFailure] = []
        for page in ward_pages(_html(fetcher.get(INDEX))):
            try:
                centers |= center_pages(_html(fetcher.get(page)), page)
            except Exception as error:
                failures.append(FetchFailure(page, repr(error)))
        listed = not failures
        for url, name in centers.items():
            try:
                document = fetcher.get(url)
                documents.append(as_json(document, url, center_facts(_html(document), name)))
            except Exception as error:
                failures.append(FetchFailure(url, repr(error), one_page=listed))
        return FetchedDocuments(documents, failures)

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        row = json.loads(document.body)
        return [
            PlaceRecord(
                kind="facility",
                external_key=urlsplit(document.url).path,
                source_url=document.url,
                name=row["name"],
                city_slug=row["area"],
                category_slug="childcare",
                address=row["address"],
                hours_text=row["hours"],
                closed_days_text=row["closed"],
                is_free=row["free"],
                official_url=document.url,
            )
        ]


def _html(document: FetchResult) -> str:
    return document.body.decode("utf-8", "replace")


KAWASAKI_CHILDREN = KawasakiChildrenAdapter(
    spec=SourceSpec(
        slug="kawasaki-children",
        name="川崎市「こども文化センター一覧」",
        url=INDEX,
        fetch_method="html",
        license=SITE_FACTS_LICENSE,
        attribution="川崎市「こども文化センター一覧」",
        commercial_use="allowed",
        permission_required=False,
        fetch_interval=timedelta(days=7),
        open_data=False,
        notes="名前、所在地、時間、休館日、利用料が無料かだけを使う。電話番号と写真は使わない。民間の児童館は載せない",
    )
)
