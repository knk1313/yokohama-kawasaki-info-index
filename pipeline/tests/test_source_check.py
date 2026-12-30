from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from info_pipeline.adapters.base import ExtractContext, FetchedDocuments, FetchFailure, SourceSpec
from info_pipeline.http import FetchResult
from info_pipeline.records import EventRecord, Occurrence, Record
from info_pipeline.source_check import check_source

DAY = date(2027, 1, 9)
SPEC = SourceSpec("t", "試し", "https://example.com", "html", "x", "x", "allowed", False, timedelta(days=1), False)


def event(key: str, days_known: bool = True) -> EventRecord:
    return EventRecord(
        external_key=key,
        source_url="https://example.com",
        name="新春コンサート",
        city_slug="yokohama-naka",
        occurrences=[Occurrence(starts_on=DAY, ends_on=DAY, days_known=days_known)],
    )


@dataclass
class Source:
    records: list[Record] = field(default_factory=list)
    failures: list[FetchFailure] = field(default_factory=list)
    down: bool = False
    spec: SourceSpec = SPEC

    def fetch(self, fetcher) -> Sequence[FetchResult]:
        if self.down:
            raise ConnectionError("down")
        return FetchedDocuments([FetchResult("https://example.com", 200, None, b"")], self.failures)

    def extract(self, document: FetchResult, context: ExtractContext) -> Sequence[Record]:
        return self.records


def check(source: Source) -> tuple[bool, str]:
    passed, lines = check_source(source, None, DAY)
    return passed, "\n".join(lines)


def test_a_source_that_reads_well_passes_and_shows_its_counts_by_ward_and_an_example():
    passed, said = check(Source([event("a"), event("b", days_known=False)]))
    assert passed
    assert "レコード 2" in said
    assert "yokohama-naka 2" in said
    assert "期間しか分からないイベント 1" in said
    assert "新春コンサート" in said


def test_a_source_that_cannot_be_reached_gives_nothing_repeats_an_id_or_lost_a_page_does_not_pass():
    assert check(Source(down=True))[0] is False
    assert check(Source())[0] is False
    assert check(Source([event("a"), event("a")]))[0] is False
    passed, said = check(Source([event("a")], [FetchFailure("https://example.com/2", "timeout")]))
    assert passed is False
    assert "https://example.com/2 timeout" in said


def test_every_record_is_shown_when_asked_so_that_the_texts_can_be_read_through():
    source = Source([event(str(number)) for number in range(9)])
    said = "\n".join(check_source(source, None, DAY, show_all=True)[1])
    assert said.count("新春コンサート") == 9
