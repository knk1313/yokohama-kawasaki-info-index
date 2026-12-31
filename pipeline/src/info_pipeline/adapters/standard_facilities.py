import csv
import io
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from info_pipeline.area import current_area
from info_pipeline.http import FetchResult
from info_pipeline.municipalities import HERE
from info_pipeline.records import in_region
from info_pipeline.texts import clean_address, nfkc, one_line
from info_pipeline.web_page import read_html

ENCODINGS = ("utf-8-sig", "cp932")
PARK_CODE = "1003"
PARK_NAME = re.compile("(?:公園|緑地|緑道)(?!センター)")
Row = Mapping[str, str]
Position = tuple[float | None, float | None]
CategoryRules = Sequence[tuple[str | None, str]]
COVERED = current_area().words.covered
area_of = HERE.area_of


def _label(text: str) -> str:
    return re.sub(r"\s|\(\d=[^()]*\)$", "", nfkc(text))


def read_table(body: bytes, needs: Sequence[str]) -> list[dict[str, str]]:
    for encoding in ENCODINGS:
        try:
            text = body.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"CSVの文字コードが{'でも'.join(ENCODINGS)}でもない")
    lines = csv.reader(io.StringIO(text, newline=""))
    labels = [_label(cell) for cell in next(lines, [])]
    missing = [name for name in needs if _label(name) not in labels]
    if missing:
        raise LookupError(f"CSVに要る列が見つからない: {'、'.join(missing)}。ある列: {'、'.join(filter(None, labels))}")
    rows = [dict(zip(labels, cells, strict=False)) for cells in lines if any(cell.strip() for cell in cells)]
    if not rows:
        raise LookupError("CSVに行がない")
    return rows


def cell(row: Row, *names: str) -> str:
    return next((value.strip() for name in names if (value := row.get(_label(name)) or "").strip()), "")


def keyed(rows: Sequence[Row]) -> list[tuple[str, Row]]:
    ids = Counter(cell(row, "ID") for row in rows)
    return [
        (cell(row, "ID") if ids[cell(row, "ID")] == 1 and cell(row, "ID") else f"name:{cell(row, '名称')}", row)
        for row in rows
    ]


def category_of(name: str, rules: CategoryRules) -> str | None:
    return next((slug for slug, words in rules if re.search(words, nfkc(name))), None)


def is_park(row: Row) -> bool:
    code = cell(row, "POIコード")
    return code == PARK_CODE if code else bool(PARK_NAME.search(cell(row, "名称")))


def position(latitude: object, longitude: object) -> Position:
    numbers = [re.search(r"\d+\.\d+", nfkc(str(value or ""))) for value in (latitude, longitude)]
    if not (numbers[0] and numbers[1]):
        return None, None
    found = float(numbers[0][0]), float(numbers[1][0])
    return found if in_region(*found) else (None, None)


def positions(rows: Sequence[Row]) -> list[Position]:
    places: dict[Position, set[str]] = {}
    found = [position(cell(row, "緯度"), cell(row, "経度")) for row in rows]
    for point, row in zip(found, rows, strict=True):
        places.setdefault(point, set()).add(clean_address(cell(row, "所在地_連結表記")))
    return [point if len(places[point]) == 1 else (None, None) for point in found]


def web_page(value: str) -> str | None:
    found = re.search(r"https?://[^\s、,;；]+", value)
    return found[0] if found else None


def full_width_brackets(text: str) -> str:
    return one_line(nfkc(text)).replace("(", "（").replace(")", "）")


def _links(html: str, page: str) -> list[str]:
    return [urljoin(page, str(a["href"])) for a in read_html(html).find_all("a", href=True)]


def newest_file(html: str, page: str, name: str) -> str:
    links = _links(html, page)
    dated = {link: found[1] for link in links if (found := re.search(rf"/{name}_?(\d{{8}})\.csv$", link))}
    if not dated:
        raise LookupError(f"{name}のCSVが、ページに見つからない: {page}")
    return max(dated, key=lambda link: dated[link])


def file_on(html: str, page: str, name: str) -> str:
    files = {link: unquote(urlsplit(link).path).rsplit("/", 1)[-1] for link in _links(html, page)}
    for date in (r"[_-]?(20\d{6})", "()"):
        written = re.compile(rf"(?:{name}){date}\.(?i:csv)")
        found = {link: match for link, file in files.items() if (match := written.fullmatch(file))}
        if found:
            return max(found, key=lambda link: found[link].groups()[-1])
    raise LookupError(f"{name}のCSVが、ページに見つからない: {page}")


def as_json(document: FetchResult, url: str, facts: Any) -> FetchResult:
    body = json.dumps(facts, ensure_ascii=False, sort_keys=True).encode()
    return replace(document, url=url, content_type="application/json", body=body)
