import re
import unicodedata

from info_pipeline.municipalities import CITIES
from info_pipeline.texts import PREFECTURE

SIMILARITY_THRESHOLD = 0.6
PLACE_DISTANCE_METERS = 200
CONTAINED_MIN_LENGTH = 4
CONTAINED_SCORE = 0.8


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKC", name).replace("ヶ", "ケ")
    return re.sub(r"[\s・、。,.]", "", text).lower()


def _trigrams(text: str) -> set[str]:
    padded = f"  {text} "
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def name_similarity(a: str, b: str) -> float:
    left, right = normalize_name(a), normalize_name(b)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    shorter, longer = sorted((left, right), key=len)
    if len(shorter) >= CONTAINED_MIN_LENGTH and shorter in longer:
        return CONTAINED_SCORE
    x, y = _trigrams(left), _trigrams(right)
    return len(x & y) / len(x | y)


def is_duplicate_candidate(a: str, b: str) -> bool:
    return name_similarity(a, b) >= SIMILARITY_THRESHOLD


KANJI_DIGITS = {"〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}


def _kanji_number(text: str) -> str:
    if "十" not in text:
        return "".join(str(KANJI_DIGITS[c]) for c in text)
    tens, _, ones = text.partition("十")
    return str((KANJI_DIGITS[tens] if tens else 1) * 10 + (KANJI_DIGITS[ones] if ones else 0))


def normalize_address(address: str) -> str:
    text = re.sub(r"\s", "", unicodedata.normalize("NFKC", address)).replace("ヶ", "ケ")
    text = text.removeprefix(PREFECTURE).replace("大字", "")
    text = re.sub(r"[〇一二三四五六七八九十]+", lambda m: _kanji_number(m.group()), text)
    text = re.sub(r"(\d)(丁目|番地の|番地|番|号)", r"\1-", text)
    text = re.sub(r"(\d)の(\d)", r"\1-\2", text)
    text = re.sub(r"[‐－ー―−]", "-", text)
    return re.sub(r"-+", "-", text).strip("-")


PART_SUFFIX = re.compile(
    r"^(?:(?:野球場|球場|町民球場|テニスコート|テニス練習場|陸上競技場|競技場|プール|体育館|武道館|弓道場|管理棟|"
    r"グラウンド|グランド|運動場|多目的広場|広場|駐車場|相撲場|ゲートボール場|ソフトボール場|サッカー場)・?)+$"
)


def is_part_of(a: str, b: str) -> bool:
    left, right = normalize_name(a), normalize_name(b)
    shorter, longer = sorted((left, right), key=len)
    if shorter == longer or not longer.startswith(shorter):
        return False
    rest = re.sub(r"[()（）\[\]［］]", "", longer[len(shorter) :])
    return bool(PART_SUFFIX.match(rest))


def place_duplicate(a: str, b: str, distance: float | None, addresses: tuple[str | None, str | None]) -> bool:
    if is_part_of(a, b) or not is_duplicate_candidate(a, b):
        return False
    if distance is not None:
        return distance <= PLACE_DISTANCE_METERS
    first, second = addresses
    if not first or not second:
        return False
    return normalize_address(first) == normalize_address(second)


VENUE_MIN_LENGTH = 4
LISTED_VENUES = re.compile(r"、(?![^（(]*[）)])")
INNER_NAME = re.compile(r"^(.+)\(([^()]+)\)$")
KIND_OF_PLACE = re.compile(
    "(?:老人|高齢者|福祉|保健|市民|区民|地区|地域|文化|芸術|国際|交流|生涯|学習|子育て|支援|活動|スポーツ|コミュニティ|ログ|こども|青少年)+"
    "(?:センター|ハウス|プラザ|ホール|会館|館)"
)
BOUNDARY = r"\s()\[\]「」、・/"
MUNICIPALITIES = tuple(normalize_name(name) for name in CITIES.values())


def _without_municipality(key: str) -> tuple[str, str] | None:
    for municipality in MUNICIPALITIES:
        if key.startswith(municipality):
            rest = key[len(municipality) :]
            if rest.startswith(("役所", "民")):
                rest = municipality[-1] + rest
            return municipality, rest.removeprefix("立")
    return None


def _bracketed_names(key: str) -> tuple[str, str]:
    names = INNER_NAME.match(key)
    if not names:
        return "", ""
    outer, inner = names.groups()
    if PART_SUFFIX.match(inner):
        return outer + inner, ""
    return outer, "" if KIND_OF_PLACE.fullmatch(inner) else inner


def _named_by_itself(venue: str, name: str) -> bool:
    text = unicodedata.normalize("NFKC", venue).replace("ヶ", "ケ").lower()
    letters = r"[\s・、。,.]*".join(re.escape(letter) for letter in name)
    return bool(re.search(rf"(?:^|[{BOUNDARY}]){letters}(?=$|[{BOUNDARY}\d])", text))


def _matched_length(venue: str, name: str) -> int:
    text, key = normalize_name(venue), normalize_name(name)
    outer, inner = _bracketed_names(key)
    anywhere = (key, outer)
    lengths = [len(alias) for alias in anywhere if len(alias) >= VENUE_MIN_LENGTH and alias in text]
    if len(inner) >= VENUE_MIN_LENGTH and _named_by_itself(venue, inner):
        lengths.append(len(inner))
    if municipal := _without_municipality(outer or key):
        municipality, short = municipal
        if len(short) >= VENUE_MIN_LENGTH and text.startswith((short, municipality + short)):
            lengths.append(len(short))
    return max(lengths, default=0)


def names_several_venues(venue: str | None) -> bool:
    if not venue:
        return False
    text = re.sub(r"\s", "", unicodedata.normalize("NFKC", venue))
    return ("①" in venue and "②" in venue) or ("(1)" in text and "(2)" in text)


def match_venue(venue: str | None, places: list[tuple[str, str]]) -> str | None:
    if not venue or names_several_venues(venue):
        return None
    listed = {_longest_match(part, places) for part in LISTED_VENUES.split(venue)} - {None}
    return None if len(listed) > 1 else _longest_match(venue, places)


def _longest_match(venue: str, places: list[tuple[str, str]]) -> str | None:
    hits: dict[str, int] = {}
    for place_id, name in places:
        if length := _matched_length(venue, name):
            hits[place_id] = max(hits.get(place_id, 0), length)
    if not hits:
        return None
    best = max(hits.values())
    winners = [place_id for place_id, length in hits.items() if length == best]
    return winners[0] if len(winners) == 1 else None
