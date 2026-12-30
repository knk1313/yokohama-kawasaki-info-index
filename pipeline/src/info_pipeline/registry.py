from info_pipeline.adapters.base import Adapter
from info_pipeline.adapters.kanagawa_libraries import KANAGAWA_LIBRARIES
from info_pipeline.adapters.kanagawa_parks import KANAGAWA_PARKS
from info_pipeline.adapters.kawasaki_children import KAWASAKI_CHILDREN
from info_pipeline.adapters.kawasaki_events import KAWASAKI_EVENTS
from info_pipeline.adapters.kawasaki_facilities import KAWASAKI_FACILITIES
from info_pipeline.adapters.yokohama_events import YOKOHAMA_EVENTS
from info_pipeline.adapters.yokohama_facilities import YOKOHAMA_HIROBA, YOKOHAMA_PLAYROOMS
from info_pipeline.adapters.yokohama_institutions import YOKOHAMA_INSTITUTIONS

ADAPTERS: dict[str, Adapter] = {
    adapter.spec.slug: adapter
    for adapter in (
        KANAGAWA_LIBRARIES,
        KANAGAWA_PARKS,
        KAWASAKI_FACILITIES,
        KAWASAKI_CHILDREN,
        YOKOHAMA_PLAYROOMS,
        YOKOHAMA_HIROBA,
        YOKOHAMA_INSTITUTIONS,
        KAWASAKI_EVENTS,
        YOKOHAMA_EVENTS,
    )
}
