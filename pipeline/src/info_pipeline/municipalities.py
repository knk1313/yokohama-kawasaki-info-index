import re
import unicodedata
from collections.abc import Iterable

from info_pipeline.area import Area, current_area

COUNTY = r"(?:[^\W\d都道府県]{1,5}郡)?"


def _plain(text: str | None) -> str:
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", text or "")).replace("ヶ", "ケ")


def _any(names: Iterable[str]) -> str:
    return "|".join(re.escape(name) for name in names) or "(?!)"


class Municipalities:
    def __init__(self, area: Area) -> None:
        self.cities = {city.slug: city.name for city in area.cities}
        self.wards = {city.slug: {_plain(ward.name): ward.slug for ward in city.wards} for city in area.cities}
        self._names = self.cities | {ward.slug: city.name + ward.name for city in area.cities for ward in city.wards}
        self._slugs = {_plain(name): slug for slug, name in self.cities.items()}
        divided = _any(_plain(city.name) for city in area.cities if city.wards)
        whole = _any(_plain(city.name) for city in area.cities if not city.wards)
        prefecture = re.escape(area.prefecture)
        ward = r"[^\d市区]{1,4}?区"
        self._ward = re.compile(rf"({divided})({ward})")
        self._whole = re.compile(rf"(?:^|\W|\d|{prefecture}){COUNTY}({whole})")
        self._city = re.compile(rf"(?:{prefecture})?\s*({_any(self.cities.values())})")
        self.at_start = re.compile(rf"^(?:{prefecture})?{COUNTY}((?:{divided}){ward}|{whole})")

    def area_name(self, slug: str | None) -> str | None:
        return self._names.get(slug or "")

    def ward_slug(self, city_slug: str, ward: str | None) -> str | None:
        return self.wards[city_slug].get(_plain(ward))

    def ward_in(self, address: str | None) -> str | None:
        text = _plain(address)
        if found := self._ward.search(text):
            return self.ward_slug(self._slugs[found[1]], found[2])
        whole = self._whole.search(text)
        return self._slugs[whole[1]] if whole else None

    def area_of(self, address: str | None) -> str | None:
        if ward := self.ward_in(address):
            return ward
        written = self._city.match(unicodedata.normalize("NFKC", address or "").strip())
        return self._slugs[_plain(written[1])] if written else None


HERE = Municipalities(current_area())
CITIES = HERE.cities
WARDS = HERE.wards
area_name = HERE.area_name
ward_slug = HERE.ward_slug
ward_in = HERE.ward_in
