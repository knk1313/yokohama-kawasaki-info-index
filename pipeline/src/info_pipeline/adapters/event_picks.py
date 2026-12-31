import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from info_pipeline import area
from info_pipeline.adapters.base import SITE_FACTS_LICENSE, ExtractContext, SourceSpec
from info_pipeline.http import FetchResult, PoliteFetcher
from info_pipeline.records import EventRecord, Occurrence, Record

REQUIRED_EVIDENCE = ("name", "occurrences", "year")


def _record(entry: dict) -> EventRecord:
    fields = dict(entry)
    record = EventRecord(
        external_key=fields.pop("key"),
        verified_at=fields.pop("checked_at"),
        source_url=fields["official_url"],
        occurrences=[Occurrence(**{"ends_on": held["starts_on"]} | held) for held in fields.pop("occurrences")],
        **{"event_status": "scheduled"} | fields,
    )
    required = [*REQUIRED_EVIDENCE, *(["audiences"] if record.audiences else [])]
    unproved = [name for name in required if not record.evidence.get(name)]
    if record.missing_required() or not record.category_slug or not record.summary or unproved:
        raise ValueError(f"公開に要る項目か根拠がない: {record.external_key}")
    return record


def parse_picks(body: bytes, now: datetime | None = None) -> list[EventRecord]:
    records = [_record(entry) for entry in json.loads(body)]
    if len({record.external_key for record in records}) != len(records):
        raise ValueError("同じkeyの催しがある")
    limit = now or datetime.now(UTC)
    future = [record.external_key for record in records if record.verified_at and record.verified_at > limit]
    if future:
        raise ValueError(f"checked_atが未来の日時になっている: {', '.join(future)}")
    return records


@dataclass(frozen=True)
class EventPicksAdapter:
    spec: SourceSpec
    folder: Path

    def fetch(self, fetcher: PoliteFetcher | None) -> Sequence[FetchResult]:
        return [
            FetchResult(
                url=f"{self.spec.url}#{path.stem}",
                status=200,
                content_type="application/json",
                body=path.read_bytes(),
            )
            for path in sorted(self.folder.iterdir())
            if path.suffix == ".json"
        ]

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return parse_picks(document.body)


def event_picks(area_id: str, folder: Path | None = None) -> EventPicksAdapter:
    return EventPicksAdapter(
        spec=SourceSpec(
            slug="event-picks",
            name="市の行事（公式サイトで確かめた一覧）",
            url=f"{area.load_area(area_id).url}/events",
            fetch_method="manual",
            license=SITE_FACTS_LICENSE,
            attribution="主催者の公式サイト",
            commercial_use="allowed",
            permission_required=False,
            fetch_interval=timedelta(days=1),
            open_data=False,
            notes="areas/<地域のID>/events/ のJSONに手で入れる。公式サイトの変更は自動では拾わない",
        ),
        folder=folder or area.AREAS / area_id / "events",
    )
