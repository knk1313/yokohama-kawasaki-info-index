from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path

from info_pipeline.adapters.base import Adapter, ExtractContext
from info_pipeline.http import PoliteFetcher
from info_pipeline.records import EventRecord, Record

SAMPLES = 3
FAILURES_SHOWN = 30


def _counted(title: str, values: Counter[str]) -> str:
    return f"  {title}: " + "、".join(f"{name} {count}" for name, count in values.most_common())


def _sample(record: Record) -> str:
    facts = record.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    return f"  例: {facts}"


def check_source(
    adapter: Adapter, fetcher: PoliteFetcher, today: date, save_to: Path | None = None
) -> tuple[bool, Iterator[str]]:
    lines = [f"{adapter.spec.slug}（{adapter.spec.name}）"]
    try:
        documents = adapter.fetch(fetcher)
    except Exception as error:
        return False, iter([*lines, f"  読めない: {error!r}"])
    failures = [(failure.url, failure.message) for failure in getattr(documents, "failures", [])]
    records: list[Record] = []
    for document in documents:
        try:
            records += adapter.extract(document, ExtractContext(today=today))
        except Exception as error:
            failures.append((document.url, repr(error)))
    if save_to:
        save_to.mkdir(parents=True, exist_ok=True)
        rows = "".join(f"{record.model_dump_json()}\n" for record in records)
        (save_to / f"{adapter.spec.slug}.jsonl").write_text(rows, encoding="utf-8")
    lines.append(f"  文書 {len(documents)}、レコード {len(records)}、読めなかったもの {len(failures)}")
    if records:
        lines.append(_counted("市と区", Counter(record.city_slug or "なし" for record in records)))
        lines.append(_counted("カテゴリ", Counter(record.category_slug or "なし" for record in records)))
        empty = Counter(
            name for record in records for name, value in record.model_dump().items() if value in (None, [], {})
        )
        lines.append(_counted("空の項目", empty))
    events = [record for record in records if isinstance(record, EventRecord)]
    if events:
        only_period = sum(any(not held.days_known for held in event.occurrences) for event in events)
        timed = sum(any(held.start_time for held in event.occurrences) for event in events)
        lines.append(f"  期間しか分からないイベント {only_period}、時刻のあるイベント {timed}")
    repeated = [key for key, count in Counter(record.external_key for record in records).items() if count > 1]
    if repeated:
        lines.append(f"  重なったID {len(repeated)}: {'、'.join(repeated[:SAMPLES])}")
    lines += [f"  失敗: {url} {message}" for url, message in failures[:FAILURES_SHOWN]]
    lines += [_sample(record) for record in records[:: max(1, len(records) // SAMPLES)][:SAMPLES]]
    return bool(records) and not failures and not repeated, iter(lines)
