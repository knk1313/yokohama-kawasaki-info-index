import re
import unicodedata
from collections.abc import Sequence
from datetime import date, time, timedelta
from typing import NamedTuple

WEEKDAYS = "月火水木金土日"
KANJI = str.maketrans("一二三四五", "12345")


class Held(NamedTuple):
    starts_on: date
    ends_on: date
    start: time | None = None
    end: time | None = None
    days_known: bool = True


Hours = tuple[time | None, time | None]
NO_HOURS: Hours = (None, None)

_CLOCK = (
    r"(?:(?P<{0}half>午前|午後)?\s*(?P<{0}hour>\d{{1,2}})"
    r"(?::(?P<{0}colon>\d{{2}})|時(?:(?P<{0}minute>\d{{1,2}})分|(?P<{0}thirty>半))?)|(?P<{0}noon>正午))"
)
_FROM = r"\s*(?:~|から|-|ー|—|–)\s*"
_START, _END = _CLOCK.format("a_"), _CLOCK.format("b_")
_RANGE = re.compile(rf"{_START}{_FROM}{_END}(?:まで|頃|ごろ)?")
_ONLY_START = re.compile(
    rf"(?:開演\s*:?\s*{_START}|{_CLOCK.format('c_')}\s*(?:(?:~|から)?\s*(?:開演|開始|スタート)|~|から))"
)
_ANY_CLOCK = re.compile(_CLOCK.format("a_"))
_NOT_THE_HOURS = re.compile(
    "受付|受け付|申込|申し込|開場|開館|閉館|集合|電話|TEL|問い?合|窓口|事務|締切|締め切|予約|整理券|休館|駐車|昼休|募集|抽選|発売",
    re.IGNORECASE,
)
_DOORS = re.compile(rf"\([^()]*(?:受付|開場|所[用要]時間)[^()]*\)|開場\s*:?\s*{_START}[/／]?|{_END}\s*開場[/／]?")
_ISO_LINE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})((?:[\s-]+\d{1,2}-\d{2}-\d{1,2}-\d{2})*)")

_DAY = r"(\d{4})年(\d{1,2})月(\d{1,2})日(?:\([^)]*\))?"
_AT = r"(\d{1,2})時(\d{1,2})分"
_SAID = re.compile(
    rf"{_DAY}(?:{_AT})?から{_DAY}(?:{_AT})?まで|{_DAY}(?:{_AT}(?:から(?:{_AT}まで)?)?)?",
)

_YEAR = r"(?:(?P<year>\d{4})[年/]|令和(?P<reiwa>\d{1,2})年)?"
_WEEKDAY = rf"(?:\(([{WEEKDAYS}])(?:曜日?)?(?:[・、]?祝日?)?\))"
_DATE = re.compile(rf"{_YEAR}(?P<month>\d{{1,2}})[月/](?P<day>\d{{1,2}})(?:日(?!目)|(?!\d))(?P<weekday>{_WEEKDAY}?)")
_NEXT_DAY = re.compile(rf"[、,・と](?P<day>\d{{1,2}})(?:日(?!目)|(?![\d月/:時回]))(?P<weekday>{_WEEKDAY}?)")
_LINE_MARK = re.compile(r"^(?:(?:[・◆■●○◇※]|\d+日目[:、]?|第?\d+回目?[:、]?|\(\d+\))\s*)*")
_OPEN_START_BEFORE_A_DATE = re.compile(rf"(?:{_ONLY_START.pattern})[\s、,・/]*(?=(?:令和)?\d{{1,4}}[月/年]\d)")
_NOT_A_THEME = re.compile(
    "申込|申し込|受付|募集|締切|締め切|抽選|発表|休|除|省|なし|無し|中止|延期|予備|雨天|ません|ない|変更|予定|未定|"
    "から|より|まで|毎|隔|曜|スタート|開始|初日|最終|終了|千秋楽|搬入|搬出|設営|撤収|以降|以後|随時|期間|会期|~|"
    "\\d日|[月/]\\d"
)
_WEEKLY = re.compile(rf"毎週((?:[{WEEKDAYS}](?:曜日?)?[・、,と]?)+)(?<=[曜日])")
_NTH = re.compile(rf"(?:毎月)?第(\d(?:[・、,と]第?\d)*)((?:[{WEEKDAYS}](?:曜日?)?[・、,と]?)+)(?<=[曜日])")
_COUNT = re.compile(r"\(?全(\d+)回\)?")
_WEEKDAYS_SAID = re.compile(rf"(?:[{WEEKDAYS}](?:曜日?)?[・、,と]?)*[{WEEKDAYS}]曜日?")
_LEFT_OUT = re.compile(r"\([^()]*(?:除く|省く)[^()]*\)|[^\s、。]*(?:除く|省く)")
_BESIDE_THE_HOURS = re.compile(
    r"毎[月週日]|第\d(?:[・、,と]第?\d)*|祝日|約|頃|ごろ|の間|\(\d+\)|第?\d+(?:回目?|日目)|"
    r"\S*(?:ホール|室|ルーム|広場|ロビー|会場|センター|館)(?:にて|で)|"
    r"[【\[]?(?:テーマ|内容|持ち物|対象|定員|場所|会場|講師|曲目|演目|参加費|費用)(?:[】\]]|\s*:|\s)[^\n]*"
)
_SESSION_LABEL = re.compile(
    rf"(?:^|(?<=[\s、。・(【\[◆■●○◇]))(?:開催|活動|実施)?(?:日時|時間|時刻)[】\]]?\s*:?\s*(?:{_DATE.pattern}\s*)?$"
)
_HARMLESS = re.compile(r"開催日時?|日程|日時|時間|開催|実施|各日|です|[\s、。,・:/()【】]")


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("〜", "~").replace("∼", "~")
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _day(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _clock(match: re.Match[str], prefix: str) -> time | None:
    if match[f"{prefix}noon"]:
        return time(12)
    hour = int(match[f"{prefix}hour"])
    minute = 30 if match[f"{prefix}thirty"] else int(match[f"{prefix}colon"] or match[f"{prefix}minute"] or 0)
    if match[f"{prefix}half"] == "午後" and hour < 12:
        hour += 12
    return time(hour, minute) if hour < 24 and minute < 60 else None


def in_order(start: time | None, end: time | None) -> Hours:
    if start is None or start.hour < 6 or (end is not None and end <= start):
        return NO_HOURS
    return start, end


def _hours(match: re.Match[str]) -> Hours:
    start, end = _clock(match, "a_"), _clock(match, "b_")
    if start and end and match["a_half"] == "午後" and not match["b_half"] and end < start and end.hour < 12:
        end = end.replace(hour=end.hour + 12)
    return in_order(start, end) if end else NO_HOURS


def _iso_sessions(text: str) -> list[tuple[date, Hours]] | None:
    sessions: list[tuple[date, Hours]] = []
    for line in plain(text).splitlines():
        match = _ISO_LINE.fullmatch(line)
        day = _day(int(match[1]), int(match[2]), int(match[3])) if match else None
        if match is None or day is None:
            return None
        numbers = [int(number) for number in re.findall(r"\d+", match[4])]
        slots = [numbers[at : at + 4] for at in range(0, len(numbers), 4)]
        if any(h1 > 23 or m1 > 59 or h2 > 23 or m2 > 59 for h1, m1, h2, m2 in slots):
            return None
        sessions += [(day, in_order(time(h1, m1), time(h2, m2))) for h1, m1, h2, m2 in slots] or [(day, NO_HOURS)]
    return sessions or None


def _about_these_days(text: str, days: Sequence[date]) -> bool:
    if _DATE.search(text):
        listed = _list_of_dates(text, min(days), max(days))
        if listed is None or set(listed[0]) != set(days):
            return False
    said = [_weekdays(found[0]) for found in _WEEKDAYS_SAID.finditer(_DATE.sub("", _LEFT_OUT.sub("", text)))]
    return not said or {day.weekday() for day in days} <= set().union(*said)


def _only_the_session(rest: str) -> bool:
    if _NOT_THE_HOURS.search(rest):
        return False
    said = _LEFT_OUT.sub("", rest.translate(KANJI) if "第" in rest else rest)
    for known in (_DATE, _NEXT_DAY, _WEEKDAYS_SAID, _BESIDE_THE_HOURS):
        said = known.sub("", said)
    return _understood(said)


def _labelled(before: str) -> bool:
    label = _SESSION_LABEL.search(before)
    if label is None or _NOT_THE_HOURS.search(before[: label.start()]):
        return False
    return _only_the_session(before[: label.start()].rpartition("\n")[2])


def hours_in(text: str, days: Sequence[date] = ()) -> Hours:
    said = _DOORS.sub(" ", re.sub(r"(\d{4})-(\d{1,2})-(\d{1,2})(?![\d-])", r"\1/\2/\3", plain(text)))
    found = [*_RANGE.finditer(said)] or [*_ONLY_START.finditer(said)]
    if len(found) != 1:
        return NO_HOURS
    (clock,) = found
    before, after = said[: clock.start()], said[clock.end() :]
    rest = f"{before} {after}"
    if _ANY_CLOCK.search(rest) or (days and not _about_these_days(rest, days)):
        return NO_HOURS
    if "開演" not in clock[0] and not _labelled(before) and not _only_the_session(rest):
        return NO_HOURS
    if clock.re is _RANGE:
        return _hours(clock)
    return in_order(_clock(clock, "a_" if clock["a_hour"] or clock["a_noon"] else "c_"), None)


def has_clock(text: str) -> bool:
    return bool(_ANY_CLOCK.search(plain(text)))


def held_in_table(cell: str) -> list[Held]:
    text = re.sub(r"\s", "", plain(cell))
    held: list[Held] = []
    at = 0
    for match in _SAID.finditer(text):
        if text[at : match.start()].strip("、,/") or not match[0]:
            break
        at = match.end()
        part = [int(value) if value else None for value in match.groups()]
        if part[0]:
            begin, end = _day(*part[0:3]), _day(*part[5:8])
            if begin is None or end is None or end < begin:
                raise ValueError(f"unreadable 日程: {match[0]}")
            held.append(Held(begin, end, days_known=begin == end))
            continue
        day = _day(*part[10:13])
        if day is None:
            raise ValueError(f"unreadable 日程: {match[0]}")
        start = time(part[13], part[14]) if part[13] is not None else None
        end_time = time(part[15], part[16]) if part[15] is not None else None
        held.append(Held(day, day, *in_order(start, end_time)))
    if not held or text[at:].strip("、,/"):
        raise ValueError(f"unreadable 日程: {text[:80]}")
    return held


def table_hours(cell: str) -> Hours:
    ranges = {_hours(match) for match in _RANGE.finditer(plain(cell))}
    return ranges.pop() if len(ranges) == 1 else NO_HOURS


def _dated(match: re.Match[str], first: date, last: date) -> date | None:
    month, day = int(match["month"]), int(match["day"])
    year = int(match["year"]) if match["year"] else int(match["reiwa"]) + 2018 if match["reiwa"] else None
    years = [year] if year else range(first.year, last.year + 1)
    inside = [found for found in (_day(y, month, day) for y in years) if found and first <= found <= last]
    return inside[0] if len(inside) == 1 and _on_its_weekday(match, inside[0]) else None


def _on_its_weekday(match: re.Match[str], day: date) -> bool:
    said = re.search(rf"[{WEEKDAYS}]", match["weekday"] or "")
    return said is None or WEEKDAYS[day.weekday()] == said[0]


def _an_open_start_may_begin_a_period(text: str) -> bool:
    before_a_date = len(_OPEN_START_BEFORE_A_DATE.findall(_RANGE.sub(" ", text)))
    return bool(before_a_date) and len(_ONLY_START.findall(_RANGE.sub(" ", text))) != len(_DATE.findall(text))


def _lines_of_dates(text: str, first: date, last: date) -> list[tuple[date, Hours]] | None:
    sessions: list[tuple[date, Hours]] = []
    numbers: list[str] = []
    themed = False
    for line in plain(text).splitlines():
        mark = _LINE_MARK.match(line)
        said = re.sub(r"\([^()]*所[用要]時間[^()]*\)", "", line[mark.end() :] if mark else line)
        numbers += re.findall(r"\d+", mark[0])[:1] if mark else []
        match = _DATE.match(said)
        if match is None or not match["weekday"]:
            return None
        day = _dated(match, first, last)
        if day is None:
            return None
        rest = said[match.end() :]
        theme = _ONLY_START.sub(" ", _RANGE.sub(" ", rest))
        if not _understood(theme):
            if _NOT_A_THEME.search(theme) or _NEXT_DAY.match(rest):
                return None
            themed = True
        sessions.append((day, hours_in(rest)))
    days = sorted({day for day, _ in sessions})
    numbered = numbers == [str(number) for number in range(1, len(sessions) + 1)]
    if themed and not numbered and len(days) != (last - first).days + 1:
        return None
    return sessions or None


def _list_of_dates(text: str, first: date, last: date) -> tuple[list[date], str] | None:
    days: list[date] = []
    rest: list[str] = []
    at = 0
    while match := _DATE.search(text, at):
        rest.append(text[at : match.start()])
        day = _dated(match, first, last)
        while day:
            days.append(day)
            at = match.end()
            following = _NEXT_DAY.match(text, at)
            if following is None:
                break
            match = following
            day = _day(days[-1].year, days[-1].month, int(match["day"]))
            if day and not (first <= day <= last and _on_its_weekday(match, day)):
                day = None
        if day is None:
            return None
    rest.append(text[at:])
    return (days, "".join(rest)) if days else None


def _weekdays(text: str) -> set[int]:
    return {WEEKDAYS.index(name[0]) for name in re.findall(rf"[{WEEKDAYS}](?:曜日?)?", text)}


def _every_week(text: str, first: date, last: date) -> tuple[list[date], str] | None:
    said = text.translate(KANJI) if "第" in text else text
    weekly, nth = list(_WEEKLY.finditer(said)), list(_NTH.finditer(said))
    if bool(weekly) == bool(nth):
        return None
    span = [first + timedelta(days=offset) for offset in range((last - first).days + 1)]
    days = {day for match in weekly for day in span if day.weekday() in _weekdays(match[1])} | {
        day
        for match in nth
        for day in span
        if day.weekday() in _weekdays(match[2]) and str((day.day + 6) // 7) in re.findall(r"\d", match[1])
    }
    return sorted(days), _NTH.sub("", _WEEKLY.sub("", said))


def _as_one_sentence(text: str) -> str:
    joined = re.sub(r"\s*([~:,、・()/月日年])\s*", r"\1", plain(text))
    return re.sub(r"\s+", "、", joined)


def _understood(rest: str) -> bool:
    return not _HARMLESS.sub("", _COUNT.sub("", rest))


def days_in(text: str, first: date, last: date) -> list[Held] | None:
    sessions = _iso_sessions(text)
    if sessions is None and _an_open_start_may_begin_a_period(plain(text)):
        return None
    sessions = sessions or _lines_of_dates(text, first, last)
    if sessions is None:
        said = _as_one_sentence(_ONLY_START.sub(" ", _RANGE.sub(" ", plain(text))))
        dates = _list_of_dates(said, first, last)
        count = _COUNT.search(said)
        repeated = None if dates else _every_week(said, first, last)
        found = dates or repeated
        if found is None or not _understood(found[1]):
            return None
        days = found[0]
        if (count and int(count[1]) != len(days)) or (repeated and not count):
            return None
        sessions = [(day, hours_in(text, days)) for day in days]
    days = [day for day, _ in sessions]
    if days != sorted(days) or days[0] != first or days[-1] != last:
        return None
    return [Held(day, day, *hours) for day, hours in sessions]


def held(cell: str, hours: str, note: str, listed: tuple[date, date] | None) -> list[Held]:
    rows = held_in_table(cell)
    if listed and (rows[0].starts_on, max(row.ends_on for row in rows)) != listed:
        rows = [Held(*listed, days_known=listed[0] == listed[1])]
    one = table_hours(hours)
    if len(rows) == 1 and not rows[0].days_known:
        dated = days_in(note, rows[0].starts_on, rows[0].ends_on) if note.strip() else None
        if dated is None:
            return rows
        return dated if any(row.start for row in dated) else [row._replace(start=one[0], end=one[1]) for row in dated]
    if any(row.start for row in rows) or not all(row.days_known for row in rows):
        return rows
    start, end = one if one[0] else hours_in(note, [row.starts_on for row in rows])
    return [row._replace(start=start, end=end) for row in rows]


def without_hours(rows: Sequence[Held]) -> bool:
    return not any(row.start for row in rows)
