import json
import os
import re
from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

AREAS = Path(__file__).resolve().parents[3] / "areas"
DEFAULT_AREA = "yokohama-kawasaki"
NOT_FOR_AN_AREA = re.compile(
    "public|private|extensions|auth|storage|realtime|vault|cron|net|graphql|graphql_public|pgbouncer|information_schema"
    "|(?:pg|supabase)_.*|.*_private"
)

AreaId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")]
Schema = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
Amenity = Literal["wifi", "power", "parking", "food_allowed", "private_room", "playground", "sandbox"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tile(_Strict):
    label: str | None = None
    row: int = Field(ge=1)
    col: int = Field(ge=1)
    rows: int = Field(default=1, ge=1)
    cols: int = Field(default=1, ge=1)


class Ward(_Strict):
    slug: AreaId
    name: str
    code: Annotated[str, StringConstraints(pattern=r"^\d{5}$")]
    tile: Tile


class City(_Strict):
    slug: AreaId
    name: str
    code: Annotated[str, StringConstraints(pattern=r"^\d{5}$")]
    tile: Tile | None = None
    wards: tuple[Ward, ...] = ()

    @model_validator(mode="after")
    def _tile_or_wards(self) -> "City":
        if bool(self.wards) == (self.tile is not None):
            raise ValueError(f"{self.slug}: a city has either wards or its own tile")
        for ward in self.wards:
            if not ward.slug.startswith(f"{self.slug}-"):
                raise ValueError(f"{ward.slug}: the slug of a ward starts with the slug of its city")
        return self


class Bounds(_Strict):
    south: float
    north: float
    west: float
    east: float


class Words(_Strict):
    around: str
    covered: str
    region: str
    homeHeading: tuple[str, ...]
    description: str
    regionGroupsNote: str
    noEventsNote: str
    facilityKinds: str
    facilityExamples: str
    shareImage: tuple[str, ...]


class PlaceFilters(_Strict):
    amenities: tuple[Amenity, ...]
    fee: bool


class Filters(_Strict):
    facility: PlaceFilters
    spot: PlaceFilters


class Area(_Strict):
    id: AreaId
    name: str
    url: Annotated[str, StringConstraints(pattern=r"^https://[^/]+$")]
    prefecture: str
    schema_name: Schema = Field(alias="schema")
    dailyImport: bool
    bounds: Bounds
    words: Words
    filters: Filters
    eventSteps: tuple[int, int, int, int]
    tileColumns: int
    cities: tuple[City, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _slugs_differ(self) -> "Area":
        slugs = [place.slug for city in self.cities for place in (city, *city.wards)]
        if len(set(slugs)) != len(slugs):
            raise ValueError("two places share a slug")
        return self

    @model_validator(mode="after")
    def _schema_of_its_own(self) -> "Area":
        if self.id != DEFAULT_AREA and NOT_FOR_AN_AREA.fullmatch(self.schema_name):
            raise ValueError(f"{self.schema_name}: the first area or Supabase uses this schema")
        return self


def area_ids() -> list[str]:
    return sorted(path.parent.name for path in AREAS.glob("*/area.json"))


@cache
def load_area(area_id: str) -> Area:
    if area_id not in area_ids():
        raise SystemExit(f"AREA={area_id} の設定がありません（ある地域: {', '.join(area_ids())}）")
    facts = json.loads((AREAS / area_id / "area.json").read_text(encoding="utf-8"))
    return Area.model_validate({"id": area_id, **facts})


def current_area() -> Area:
    return load_area(os.environ.get("AREA", "").strip() or DEFAULT_AREA)


def module_name(area_id: str) -> str:
    return re.sub("-", "_", area_id)
