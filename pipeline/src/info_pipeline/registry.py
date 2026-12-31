from collections import Counter
from collections.abc import Iterable
from importlib import import_module

from info_pipeline.adapters.base import Adapter
from info_pipeline.area import current_area, module_name


def by_slug(adapters: Iterable[Adapter]) -> dict[str, Adapter]:
    listed = list(adapters)
    twice = [slug for slug, count in Counter(adapter.spec.slug for adapter in listed).items() if count > 1]
    if twice:
        raise SystemExit(f"情報源のIDが重なっています: {', '.join(twice)}")
    return {adapter.spec.slug: adapter for adapter in listed}


def adapters_of(area_id: str) -> dict[str, Adapter]:
    name = f"info_pipeline.areas.{module_name(area_id)}"
    try:
        sources = import_module(name)
    except ModuleNotFoundError as error:
        if error.name != name:
            raise
        file = f"pipeline/src/{name.replace('.', '/')}.py"
        raise SystemExit(f"AREA={area_id} の情報源の一覧がありません（{file} に ADAPTERS を書いてください）") from None
    return by_slug(sources.ADAPTERS)


ADAPTERS = adapters_of(current_area().id)
