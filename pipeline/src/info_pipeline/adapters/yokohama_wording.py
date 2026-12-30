import re
from datetime import date

SPAN = r"(\d{1,2}:\d{2})〜(\d{1,2}:\d{2})"
SUNDAY = "日・祝日"
USUAL_THEN_SUNDAY = re.compile(
    rf"(?:(平日・土|平日|月〜土)[はの:、 ]*)?{SPAN}"
    rf"[、。 （]*{SUNDAY}[はの:、 ]*(?:(\d{{1,2}}:\d{{2}})?〜)?(\d{{1,2}}:\d{{2}})"
    r"[ ）]*(?:閉館)?(?P<rest>（[^（）]*）)?"
)
SPAN_THEN_DAYS = re.compile(rf"{SPAN}（(平日|月〜土)）[、。 ]*{SPAN}（{SUNDAY}）")
HOLIDAY = r"(?:国民の)?(?:祝日|祝祭日|祭日|祝・休日|祝休日|休日)"
WEEKDAY = r"(?:第[\d・第]+)?[月火水木金土日]曜日"
MOVED = re.compile(
    rf"[、。 ]*（*(?:但し|ただし)?、?(?:当日が|その日が|{WEEKDAY}が)?"
    rf"(?:{HOLIDAY}が{WEEKDAY}|{HOLIDAY}(?=[のにと]))"
    r"(?:に(?:当|あ)たる|と重なる|の)?(?:場合|とき|時)[はに]?、?(?:その)?"
    r"(?P<to>翌平日|次の平日|直後の休日でない日|直後の平日|翌開館日|翌日|次の日|翌[火水木金土日]曜日?)"
    r"(?:とする|に振替え?|が休館日?(?:となります)?)?。?）*"
)
CLOSED_UNTIL = re.compile(r"(\d{4})年(\d{1,2})月[^。]*まで(?:休館|休園|閉館)")
LABEL = re.compile(
    r"(?:定期)?(?:休館日?|休園・休館日|休園日?|施設点検日)[:。 ]*"
    r"(?=第|毎|最終|年末|施設点検日|[月火水木金土日]曜)"
)


def weekly_hours(text: str) -> str:
    value = re.sub(r"・{2,}|…+", " ", text).replace("祭日", "祝日").replace("★", "、").replace("/", "、")
    value = re.sub(r"平 日", "平日", re.sub(r"祝 日", "祝日", value))
    value = re.sub(r"日[・、]?祝(?!日)", SUNDAY, re.sub(r"日[・、]?祝日(?:・休日)?", SUNDAY, value))
    value = re.sub(r"^(?:開館時間|・)[: ]*", "", value).replace("。・", "。")
    value = re.sub(r"[。、]*(?:但し|ただし)、?", "、", value)
    value = re.sub(r"平日 ?（?月〜土）?", "月〜土", value).replace("下記を除く日", "月〜土")
    value = re.sub(r"平日[: ]*(?=\d)", "平日 ", re.sub(r"(?<=\d{2})。休日[: ]*(?=\d)", "、休日 ", value))
    if found := SPAN_THEN_DAYS.fullmatch(value):
        opens, closes, named, sunday, until = found.groups()
        return f"{named} {opens}〜{closes}、{SUNDAY} {sunday}〜{until}"
    if found := USUAL_THEN_SUNDAY.fullmatch(value):
        named, opens, closes, sunday, until, rest = found.groups()
        days = "平日" if named == "平日" else "月〜土"
        return f"{days} {opens}〜{closes}、{SUNDAY} {sunday or opens}〜{until}{rest or ''}"
    return value


def _where_to(match: re.Match[str]) -> str:
    said = match["to"]
    to = said if said == "翌開館日" else "翌平日" if re.search("平日|休日でない", said) else "翌日"
    return f"（祝日の場合は{to}）"


def closed_weekdays(text: str, today: date) -> str:
    parts = text.split("。")
    if any(_over(part, today) for part in parts):
        parts = [part for part in parts if not _over(part, today) and not re.fullmatch(r"\D*長期休館", part)]
    value = "。".join(parts).removeprefix("毎月")
    value = re.sub(r"^[*☆・●■ ]+|(?<=。)[*☆・●■ ]+|（\d） *", "", value).replace("年末 年始", "年末年始")
    value = re.sub(r"(?<=日)[~～から]+翌年(?=\d)|(?<=日)から(?=\d)", "〜", value)
    value = re.sub(r"年末年始[はの]?（?(\d+月\d+日〜\d+月\d+日)）?", r"年末年始（\1）", value)
    value = re.sub(r"(?:が施設点検日|は定期点検日|（保守点検日）)", "", value)
    value = re.sub(r"(?:が休館日です|日となります)$", "", value)
    value = MOVED.sub(_where_to, LABEL.sub("", value))
    value = re.sub(r"(?<=[日）])(?:[。、・ ]|及び)*(?=年末年始)", "、", value)
    return re.sub(r"(?<=曜日)・(?=[月火水木金土日]曜日)", "、", value)


def _over(sentence: str, today: date) -> bool:
    until = CLOSED_UNTIL.search(sentence)
    return bool(until) and (int(until[1]), int(until[2])) < (today.year, today.month)
