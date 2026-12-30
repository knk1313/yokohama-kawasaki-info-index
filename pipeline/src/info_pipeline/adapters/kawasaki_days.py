import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

from info_pipeline.texts import nfkc

LONG_RUN = 7
DAY = timedelta(days=1)
WEEKDAYS = "月火水木金土日"
COURSE = re.compile("講座|教室|講習|研修|セミナー")

Entry = tuple[date, str | None, str | None]
MonthDay = tuple[int, int]

_CIRCLED = re.compile("[①-⑳]")
_READING = re.compile(r"\([ぁ-んァ-ヶー]+\)")
_WEEKDAY_OF_A_DATE = re.compile(
    rf"(?<=\d)(日?)\s*\([{WEEKDAYS}](?:曜日?)?(?:[・、]?(?:祝日?|休日?|振休|元日))?\)\s*(?P<next>(?=\d))?"
)
_MONTH_DAY = r"\d{1,2}(?:月\s*|/)\d{1,2}(?!\d)日?"
_DAY_ONLY = r"\d{1,2}(?:日|(?![\d:時分回名人円年月/]))"
_DATES = rf"(?:\d{{4}}年\s*)?{_MONTH_DAY}(?:\s*[、,・~〜\-]?\s*{_MONTH_DAY}|\s*[、,・~〜\-]\s*{_DAY_ONLY})*"
_EACH_DATE = re.compile(r"([~〜\-])?\s*(?:(\d{1,2})(?:月\s*|/))?(\d{1,2})日?")
_BECAUSE = (
    rf"(?:(?:祝日?|[{WEEKDAYS}]曜日?)(?:の|に)?(?:ため|為|つき)、?|"
    r"(?:年末年始|(?:施設|設備)?点検日?)(?:(?:の|に)?(?:ため|為|つき))?、?)?"
)
_CLOSED = "(?:お|全館|終日)?(?:休み|休館|休室|休講|休止|休業|休園)|除く|除き"
_MAYBE = "(?!時間|明け|あり|(?:する|になる|となる|の)?(?:場合|可能性|こと))"
_OFF = re.compile(
    rf"({_DATES})\s*(?:は|を|が|も)?\s*{_BECAUSE}\s*(?:{_CLOSED}){_MAYBE}(?:日|です|します|[にと]なります)?"
)
_SPARE = re.compile(rf"予備日\s*:?\s*{_DATES}")
_EVERY_WEEK = re.compile(rf"毎週([{WEEKDAYS}](?:曜日?)?(?:[・、]?[{WEEKDAYS}]曜日?)*)")
_TIMES_HELD = re.compile(r"(?:の)?全\s*(\d{1,2})\s*回")

_CLOCK = re.compile(r"(午前|午後)?\s*(\d{1,2})\s*(?::\s*(\d{2})|時(?:\s*(\d{1,2})\s*分|(半))?)")
_HOUR_WORDS = re.compile(
    "(?:最終)?(?:開場|開演|開始|開館|開室|閉館|閉室|終了|終演|受付|入場|入館|入室|展示)|(?:開催|実施|所要)?(?:時間|時刻)|"
    "初日|最終日|午前|午後|正午|から|より|まで|予定|目安|未定|です|します|となります|になります|頃|ごろ|[~〜はがにの:]"
)
_NOTHING_OF_DAYS = re.compile(
    "(?:(?:観覧|入場|入館|参加|鑑賞)?費?料?は?(?:無料|自由)|(?:時間内)?(?:入退場|出入り)は?自由|先着順|雨天決行|"
    "(?:事前|要|当日)*(?:予約|申込み?|申し込み)(?:不要|制|が?必要)?|(?:会期中|期間中)?は?(?:毎日|無休)(?:開催|開館|開室)?)(?:です)?"
)
_AT_A_PLACE = re.compile(
    r"[^\s:]{0,20}?(?:館|園|所|センター|ホール|ロビー|コーナー|プラザ|ギャラリー|学校|ビル|広場)[^\s:]{0,8}?(?:にて|で)"
    "(?:実施|開催|展示)(?:します|しています|いたします|予定|です)?"
)
_NOT_EVERY_DAY = re.compile("週|毎|隔|第|のみ|だけ|以外|奇数|偶数|平日|土日|祝|休|除|限")
_AROUND_A_LIST = re.compile(
    "(?:開催|実施|開館|開室|展示|会期|日程|日時|期間|日|のみ|だけ|限り|です|します|まで|は|の|に|と|:)*"
)
_ONLY = re.compile("のみ|だけ|限り|開催|実施|開館|開室")


@dataclass(frozen=True)
class Session:
    starts_on: date
    ends_on: date
    start: str | None
    end: str | None
    days_known: bool = True

    def facts(self) -> list[Any]:
        return [self.starts_on.isoformat(), self.ends_on.isoformat(), self.start, self.end, self.days_known]


def _clock(value: object) -> str | None:
    found = re.match(r"([01]\d|2[0-3]):([0-5]\d)", str(value or ""))
    return found[0] if found else None


def _entry(row: Mapping[str, Any]) -> tuple[Entry, str]:
    start, end = _clock(row.get("time_from")), _clock(row.get("time_to"))
    if start == "00:00" and (end is None or end == "00:00" or end >= "23:50"):
        start = end = None
    if start and end and end <= start:
        end = None
    return (date.fromisoformat(str(row["date"])[:10]), start, end), _plain_note(str(row.get("time_ext") or ""))


def _plain_note(text: str) -> str:
    note = _READING.sub("", nfkc(_CIRCLED.sub(" ", text)))
    note = _WEEKDAY_OF_A_DATE.sub(lambda found: found[1] + ("" if found["next"] is None else " "), note)
    return re.sub(r"から(?=\s*\d{1,2}[月/])", "~", note)


def _month_days(text: str) -> tuple[set[MonthDay], list[tuple[MonthDay, MonthDay]]]:
    days: list[MonthDay] = []
    spans = []
    month = 0
    for found in _EACH_DATE.finditer(re.sub(r"\d{4}年\s*", "", text)):
        month = int(found[2] or month)
        day = (month, int(found[3]))
        if found[1] and days:
            spans.append((days[-1], day))
        days.append(day)
    return set(days), spans


def _inside(day: date, days: set[MonthDay], spans: Sequence[tuple[MonthDay, MonthDay]]) -> bool:
    here = (day.month, day.day)
    return here in days or any(
        first <= here <= last if first <= last else here >= first or here <= last for first, last in spans
    )


def _off(day: date, text: str) -> bool:
    return any(_inside(day, *_month_days(found[1])) for found in _OFF.finditer(text))


def _listed(text: str, entries: Sequence[Entry]) -> set[date] | None:
    plain = _SPARE.sub("", _OFF.sub("", text))
    count = _TIMES_HELD.search(plain)
    dates = {day for found in re.finditer(_DATES, plain) for day in _month_days(found[0])[0]}
    if not count or len(dates) != int(count[1]):
        return None
    return {entry[0] for entry in entries if (entry[0].month, entry[0].day) in dates} or None


def _runs(entries: Sequence[Entry]) -> list[list[Entry]]:
    ordered = sorted(entries, key=lambda e: (e[1] or "", e[2] or "", e[0]))
    runs: list[list[Entry]] = [ordered[:1]] if ordered else []
    for before, after in pairwise(ordered):
        if after[1:] == before[1:] and after[0] - before[0] == DAY:
            runs[-1].append(after)
        else:
            runs.append([after])
    return runs


def _span(run: Sequence[Entry], days_known: bool = True) -> Session:
    return Session(run[0][0], run[-1][0], run[0][1], run[0][2], days_known)


def _minutes(clock: re.Match[str]) -> int:
    half, hour, colon, minute, thirty = clock.groups()
    late = 12 if half == "午後" and int(hour) < 12 else 0
    return (int(hour) + late) * 60 + (30 if thirty else int(colon or minute or 0))


def _only_hours(clause: str) -> bool:
    return not _HOUR_WORDS.sub("", _CLOCK.sub("", clause)).strip()


def _says_nothing_of_days(clause: str) -> bool:
    if _NOTHING_OF_DAYS.fullmatch(clause):
        return True
    return not _NOT_EVERY_DAY.search(clause) and (_only_hours(clause) or bool(_AT_A_PLACE.fullmatch(clause)))


def _is_about_the_hours_of_an_end(clause: str, run: Sequence[Entry]) -> bool:
    found = re.match(rf"({_MONTH_DAY})\s*は(?=.*\d)", clause)
    ends = {(entry[0].month, entry[0].day) for entry in (run[0], run[-1])}
    return bool(found and _month_days(found[1])[0] <= ends and _only_hours(clause[found.end() :]))


def _days_in_note(text: str, run: Sequence[Entry]) -> list[Entry] | None:
    clauses = [part.strip() for part in re.split(r"[。\n\r※*()\[\]【】]|\s/\s|(?<=[^\d日])[、,]|\s+(?=\D)", text)]
    dated = []
    for clause in filter(None, clauses):
        if re.search(_DATES, clause):
            if not _is_about_the_hours_of_an_end(clause, run):
                dated.append(clause)
        elif not _says_nothing_of_days(clause):
            return None
    if not dated:
        return list(run)
    around = [_CLOCK.sub(" ", re.sub(_DATES, " ", clause)) for clause in dated]
    if any(not _AROUND_A_LIST.fullmatch(re.sub(r"[\s、,・~〜\-]", "", words)) for words in around):
        return None
    listed: set[MonthDay] = set()
    for found in re.finditer(_DATES, "\n".join(dated)):
        days, spans = _month_days(found[0])
        listed |= days | {(day.month, day.day) for day, *_ in run if spans and _inside(day, set(), spans)}
    held = [entry for entry in run if (entry[0].month, entry[0].day) in listed]
    if len(held) != len(listed) or (len(listed) == 1 and not _ONLY.search("".join(around))):
        return None
    hours = {_minutes(clock) for clause in dated for clock in _CLOCK.finditer(clause)}
    usual = {int(clock[:2]) * 60 + int(clock[3:]) for clock in run[0][1:] if clock}
    return held if hours <= usual else [(day, None, None) for day, *_ in held]


def _long_run(run: Sequence[Entry], text: str, course: bool) -> list[Session]:
    first, last = run[0][0], run[-1][0]
    if (first.month, first.day) == (last.month, last.day):
        return [_span(run[:1])]
    unsure = [_span(run, days_known=False)]
    possible = [entry for entry in run if not _off(entry[0], text)]
    rest = _SPARE.sub(" ", _OFF.sub(" ", text))
    count, weekly = _TIMES_HELD.search(rest), _EVERY_WEEK.search(rest)
    rest = _TIMES_HELD.sub(" ", rest)
    if weekly:
        named = [WEEKDAYS.index(day) for day in re.sub("曜日?", "", weekly[1]) if day in WEEKDAYS]
        possible = [entry for entry in possible if entry[0].weekday() in named]
        rest = rest.replace(weekly[0], " ")
    held = _days_in_note(rest, possible) if possible else None
    if not held or (count and int(count[1]) != len(held)):
        return unsure
    if weekly or len(held) < len(possible):
        return [_span([entry]) for entry in held]
    return unsure if course else [_span(part) for part in _runs(held)]


def sessions(rows: Sequence[Mapping[str, Any]], name: str) -> list[Session]:
    texts: dict[Entry, str] = {}
    for row in rows:
        entry, text = _entry(row)
        texts[entry] = f"{texts[entry]}\n{text}" if entry in texts and text not in texts[entry] else text
    every = "\n".join(dict.fromkeys(texts.values()))
    if len(re.findall("開演", every)) > 1:
        texts = {(day, None, None): text for (day, _, _), text in texts.items()}
    found: list[Session] = []
    singles: list[Entry] = []
    for run in _runs(list(texts)):
        said = "\n".join(dict.fromkeys(texts[entry] for entry in run))
        if len(run) >= LONG_RUN:
            found += _long_run(run, said, bool(COURSE.search(name)))
        else:
            singles += run
    held = [entry for entry in singles if not _off(entry[0], texts[entry])]
    if singles and not held and not found:
        days = [entry[0] for entry in singles]
        return [Session(min(days), max(days), None, None, days_known=False)]
    listed = _listed(every, held)
    found += [_span([entry]) for entry in held if listed is None or entry[0] in listed]
    return sorted(found, key=lambda s: (s.starts_on, s.ends_on, s.start or "", s.end or ""))
