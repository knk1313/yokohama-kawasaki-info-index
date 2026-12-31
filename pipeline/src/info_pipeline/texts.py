import re
import unicodedata

from info_pipeline.area import current_area

PREFECTURE = current_area().prefecture


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def one_line(text: str) -> str:
    return re.sub(r"[\s　]+", " ", text).strip()


JAPANESE = re.compile("[ぁ-ゖァ-ヺ一-鿿々〆]")
WIDE_MARKS = str.maketrans({"!": "！", "?": "？", "(": "（", ")": "）"})
_NARROW = re.compile("[０-９Ａ-Ｚａ-ｚ＆＋％＃＠＊＝＿＇＂！？（）～]|[ｦ-ﾟ]+")
_BETWEEN_NARROW = re.compile(r"(?<=[0-9A-Za-z])[：．，／－](?=\s*[0-9A-Za-z])")


def tidy_text(text: str) -> str:
    value = _NARROW.sub(lambda found: nfkc(found[0]), text)
    value = one_line(_BETWEEN_NARROW.sub(lambda found: nfkc(found[0]), value))
    if not JAPANESE.search(value):
        return re.sub(r"(?<=\d)\s*[~〜]\s*(?=\d)", "〜", value)
    value = re.sub(r"(?<!/)~", "〜", value).translate(WIDE_MARKS)
    return re.sub(r"\s*（\s*|\s+）", lambda found: found[0].strip(), value)


KANJI = {"一": "1", "二": "2", "三": "3", "四": "4", "五": "5", "六": "6", "七": "7", "八": "8", "九": "9"}


def clean_address(raw: str) -> str:
    text = one_line(raw).removeprefix(PREFECTURE)
    text = re.sub(r"(?<=\d)ー(?=\d)", "-", re.sub(r"[‐‑–—−ｰ－]", "-", nfkc(text))).replace("ニ子", "二子")
    text = re.sub(r"(?<=[^\d\s]) (?=\d+-\d)", "", text, count=1)
    text = re.sub(
        r"^(\D+\d(?:[\d\-]*\d)?(?:[A-Z](?=$|[\s(棟号室]))?)(?![A-Z](?:$|[\s(棟号室]))(?=[^\d\-\s番丁号のー,、・(])",
        r"\1 ",
        text,
    )
    return tidy_text(text)


TIME = re.compile(r"(午前|午後)?(\d{1,2})(?:時(\d{1,2})分|時(半)?|:(\d{2}))")


def clock(match: re.Match[str]) -> str:
    half, hour, minute, thirty, colon = match.groups()
    value = int(hour) + (12 if half == "午後" and int(hour) < 12 else 0)
    return f"{value}:{'30' if thirty else (minute or colon or '00').zfill(2)}"


def tidy_hours(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    value = one_line(nfkc(text)).replace("正午", "12:00")
    value = re.sub(r"[~～\-](?=\s*(?:午前|午後|\d|翌|[月火水木金土日祝]))", "〜", value)
    value = TIME.sub(clock, value).replace("から", "〜").replace("まで", "")
    value = re.sub(r"\s*〜\s*", "〜", value)
    value = re.sub(r"([月火水木金土日])曜日?", r"\1", value).replace("祝祭日", "祝日")
    value = re.sub(r"日[・、](?=祝日)|日及び(?=祝日)", "日・", value)
    ends = re.fullmatch(r"(\d+:\d{2})〜(\d+:\d{2})\(日[、・]?祝日は?〜(\d+:\d{2})\s*\)", value)
    if ends:
        value = f"月〜土 {ends[1]}〜{ends[2]}、日・祝日 {ends[1]}〜{ends[3]}"
    value = re.sub(r"(?<=\d{2}) (?=[日祝])", "、", value)
    value = value.replace("平日・土9", "平日・土 9")
    return value.replace("(", "（").replace(")", "）").strip("。 ")


def tidy_closed(text: str | None) -> str | None:
    if not text or not text.strip():
        return None
    value = one_line(nfkc(text))
    value = re.sub(r"第([一二三四五])(?=[月火水木金土日・])", lambda m: f"第{KANJI[m.group(1)]}", value)
    value = re.sub(r"(?<=[\d日])\s*[~～\-]\s*(?=\d)", "〜", value)
    value = re.sub(r"\s*\(\s*", "（", value).replace(")", "）")
    value = re.sub(r"^(?:休館日?|休園日?|館日)は", "", value)
    value = re.sub(r"^施設点検日により(第\d[月火水木金土日]曜)休館", r"\1日", value)
    value = re.sub(r"(第\d[月火水木金土日]曜)(?!日)", r"\1日", value)
    value = re.sub(r"年末年始休館日 ?は? ?|年末年始 (?=\d)", "年末年始は", value)
    value = re.sub(r"年末年始は(\d+[月/]\d+日?〜\d+[月/]\d+日?)", r"年末年始（\1）", value)
    value = re.sub(r"年末年始[はの（]*(\d+[月/]\d+日?〜\d+[月/]\d+日?)[）は休館]*", r"年末年始（\1）", value)
    value = value.replace("；", "、").replace(";", "、")
    value = re.sub(
        r"（施設点検日[)）]?|(?:。|、)?この日が祝日の場合[はのその、]*翌日",
        lambda m: "" if "施設点検日" in m[0] else "（祝日の場合は翌日）",
        value,
    )
    value = re.sub(
        r"（(?:その日が|この日が|第\d[月火水木金土日]曜日が)?(?:国民の)?(?:祝日|祝休日|休日)(?:に当た(?:る|り)|と重な(?:った|る)|に当たる|の)?(?:場合|とき)?は?、?(?:その)?翌日(?:に振替|が休館|も)?）",
        "（祝日の場合は翌日）",
        value,
    )
    value = re.sub(
        r"（(?:祝日|休日)(?:の時|に当たる場合|にあたる場合)?はその直後の(?:休日でない日|平日)）",
        "（祝日の場合は翌平日）",
        value,
    )
    value = re.sub(r"設備点検$", "設備点検日", value.replace("毎月第", "第").replace("毎週", ""))
    value = re.sub(r"(?<=[日）])年末年始(?=（|$)", "、年末年始", value)
    return re.sub(r"[、。]{2,}", "、", value).strip("。、 ") or None


def yes(value: str) -> bool:
    return value == "1"


FLOORS = re.compile(r"^(?:(?:地下)?\d+\s*(?:階|F)[・、~～]*)+\s*")


EMOJI = re.compile("[\U0001f000-\U0001faff\ufe0f]")
CALL_FOR_PEOPLE = re.compile(
    r"(?<=\S)\s*(?:の)?参加者(?:を|の)?大?募集(?:中|開始|について|のお知らせ)?(?:です|(?:いた)?します|し?ています)?[！!♪☆★。\s]*$"
)


def event_name(raw: str) -> str:
    text = EMOJI.sub("", raw).replace(" / ", " ")
    text = re.sub(r"^[^()（）\s]{1,3}\)\s*", "", text)
    text = re.sub(r"^【[\d/,、・（）()月火水木金土日]+開催[！!]?】", "", text.strip())
    text = tidy_text(CALL_FOR_PEOPLE.sub("", text.strip()).lstrip("◇☆ 　"))
    return text.replace("コミニュティ", "コミュニティ")


NOT_LISTED = re.compile(
    r"(?:利用者|受講者)募集|休館|追加募集中$|(?<!参加者)(?<!参加者大)募集[！!]*$|募集について$|受付終了"
)

LONGEST_FEE = 40
MORE_TO_PAY = "（ほかに費用がかかる場合あり）"
_LABEL = re.compile(r"[＊*【\[■◆●◎※\s]*(?:費用|参加費|料金|受講料)[＊*】\]:：\s]*")
_FREE = re.compile(
    r"(?:参加費?|観覧|入場|入館|受講|聴講|鑑賞|見学|体験)?(?:費|料|料金)?(?:は|:)?\s*無料(?:です)?(?=$|[。、.!(※\s])"
)
_FREE_IN_PART = re.compile("(?:修理|基本|入場|観覧|参加費?)は?無料")
_NOTHING_TO_PAY = re.compile(
    r"[^。、\s()]*(?:無料|不要|なし|かかりません)(?:です)?|[^。、\s()]*(?:費|代|料)(?:も|は)?込み?"
)
_MAY_COST = re.compile("円|¥|有料|費|料(?!理)|代(?!表|わり)|別途|一部|但し|ただし|購入")
_COSTS = re.compile(r"\d\s*円|¥\s*\d|(?:費|料|券)\s*:?\s*\d[\d,]{2,}|^有料")
_PARTY = re.compile("交流会|懇親会|親睦会|打ち?上げ")
_FOR_SOME = re.compile(
    r"一部|(?:\d回目?|\d日|\d/\d+)のみ|希望(?:する|の|者)|^(?:飲食|物?販売|ワークショップ)[^\d]*有料"
)


def _price(text: str) -> str:
    plain = re.sub(r"[¥￥]\s*(\d[\d,]*)", r"\1円", tidy_text(text))
    return re.sub(r"(?<!\d)(\d{1,3})\.(?=\d{3}\s*円)", r"\1,", plain)


def fee_of(name: str, *texts: str) -> tuple[bool | None, str | None]:
    lines = [one_line(line).lstrip("※＊* ") for text in texts for line in re.split(r" / |[\r\n]+", text or "")]
    lines = [line for line in lines if line and not _LABEL.fullmatch(line)]
    lines = [re.sub(r"^参加費\s*[:：]\s*", "", re.sub(r"(?<![\d,])0\s*円", "無料", tidy_text(line))) for line in lines]
    if not lines:
        return (True if re.search(r"【[^】]*無料[^】]*】|無料(?:体験会|開催)", name) else None), None
    first, whole = nfkc(lines[0]), nfkc("\n".join(lines))
    shown = lines[0]
    if not _MAY_COST.search(first) or (_FREE.match(first) and not _MAY_COST.search(_NOTHING_TO_PAY.sub("", first))):
        later = next((line for line in lines[1:] if _MAY_COST.search(_NOTHING_TO_PAY.sub("", nfkc(line)))), None)
        shown = f"{shown.rstrip('。')}。{later}" if later else shown
    short = _price(shown) if len(shown) <= LONGEST_FEE and re.search("[円¥料費]", nfkc(shown)) else None
    free = _FREE.match(first)
    if free:
        if not _MAY_COST.search(_NOTHING_TO_PAY.sub("", whole)):
            return True, None
        return None, short or f"{free[0].strip()}{MORE_TO_PAY}"
    if _FREE_IN_PART.search(first):
        return None, short or _price(lines[0])
    costly = [part for part in re.split(r"[。\n]", whole) if _COSTS.search(part)]
    party = None if _PARTY.search(name) else _PARTY
    if costly and not all(_FOR_SOME.search(part) or (party and party.search(part)) for part in costly):
        return False, short
    return None, short


CONTACT = re.compile(r"[\w.+-]+@[\w-]+\.\w|(?<!\d)0\d{1,4}[-‐ー(]\d{1,4}[-‐ー)]\d{3,4}(?!\d)|(?<!\d)0\d{9,10}(?!\d)")


def without_contact(text: str | None) -> str | None:
    return None if text is None or CONTACT.search(nfkc(text)) else text


GROWN = {"高校生", "大学生", "社会人", "高齢者"}


def said_audiences(targets: list[str]) -> list[str]:
    named = set(targets)
    if GROWN | {"中学生", "小学生"} <= named:
        return ["どなたでも"] if {"幼児", "乳児"} <= named else ["小学生から高齢者まで"]
    if GROWN <= named and not named & {"中学生", "小学生", "幼児", "乳児"}:
        return ["高校生以上"]
    return targets
