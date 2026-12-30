import re
import unicodedata

CITIES = {"yokohama": "横浜市", "kawasaki": "川崎市"}
WARDS = {
    "yokohama": {
        "鶴見区": "yokohama-tsurumi",
        "神奈川区": "yokohama-kanagawa",
        "西区": "yokohama-nishi",
        "中区": "yokohama-naka",
        "南区": "yokohama-minami",
        "保土ケ谷区": "yokohama-hodogaya",
        "磯子区": "yokohama-isogo",
        "金沢区": "yokohama-kanazawa",
        "港北区": "yokohama-kohoku",
        "戸塚区": "yokohama-totsuka",
        "港南区": "yokohama-konan",
        "旭区": "yokohama-asahi",
        "緑区": "yokohama-midori",
        "瀬谷区": "yokohama-seya",
        "栄区": "yokohama-sakae",
        "泉区": "yokohama-izumi",
        "青葉区": "yokohama-aoba",
        "都筑区": "yokohama-tsuzuki",
    },
    "kawasaki": {
        "川崎区": "kawasaki-kawasaki",
        "幸区": "kawasaki-saiwai",
        "中原区": "kawasaki-nakahara",
        "高津区": "kawasaki-takatsu",
        "多摩区": "kawasaki-tama",
        "宮前区": "kawasaki-miyamae",
        "麻生区": "kawasaki-asao",
    },
}

_NAMES = CITIES | {slug: CITIES[city] + ward for city, wards in WARDS.items() for ward, slug in wards.items()}
_WARD = re.compile(r"(横浜市|川崎市)([^\d市区]{1,4}?区)")
_SLUGS = {name: slug for slug, name in CITIES.items()}


def _plain(text: str | None) -> str:
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", text or "")).replace("ヶ", "ケ")


def area_name(slug: str | None) -> str | None:
    return _NAMES.get(slug or "")


def ward_slug(city_slug: str, ward: str | None) -> str | None:
    return WARDS[city_slug].get(_plain(ward))


def ward_in(address: str | None) -> str | None:
    found = _WARD.search(_plain(address))
    return ward_slug(_SLUGS[found[1]], found[2]) if found else None
