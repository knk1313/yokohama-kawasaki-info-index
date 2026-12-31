"use client";

import { useMemo, useState } from "react";
import {
  NoMatchingParks,
  ParkCount as ParkCountView,
  ParkFilters as ParkFiltersView,
  ParkItems,
  PositionNote as PositionNoteView,
  UnknownNote as UnknownNoteView,
} from "@/area/ParkFinder";
import { PARK_FEATURES, filterParks, isPlaced, unknownFeatureNote, type Park, type ParkFeature } from "@/lib/parks/parks";
import { placePath } from "@/lib/search/mappers";
import { ParkMap } from "./ParkMap";
import { BLOCK_CREDIT } from "./credits";

export function ParkFilters({ parks, features, onChange }: { parks: readonly Park[]; features: readonly ParkFeature[]; onChange: (features: ParkFeature[]) => void }) {
  const offered = PARK_FEATURES.filter((feature) => parks.some((park) => park.features.includes(feature)));
  return <ParkFiltersView features={offered} pressed={features} onChange={onChange} />;
}

export function ParkCount({ parks }: { parks: readonly Park[] }) {
  const unplaced = parks.filter((park) => !isPlaced(park)).length;
  return <ParkCountView total={parks.length} unplaced={unplaced < parks.length ? unplaced : 0} />;
}

export function ParkList({ parks }: { parks: readonly Park[] }) {
  return <ParkItems parks={parks.map((park) => ({ id: park.id, name: park.name, href: placePath("spot", park.id), features: park.features }))} />;
}

export function PositionNote({ parks }: { parks: readonly Park[] }) {
  return <PositionNoteView placed={parks.some(isPlaced)} credits={parks.some((park) => park.approximate) ? [BLOCK_CREDIT] : []} />;
}

export function UnknownNote({ features }: { features: readonly ParkFeature[] }) {
  return <UnknownNoteView note={unknownFeatureNote(features)} />;
}

export function ParkFinder({ parks }: { parks: readonly Park[] }) {
  const [features, setFeatures] = useState<ParkFeature[]>([]);
  const shown = useMemo(() => filterParks(parks, features), [parks, features]);
  const pins = useMemo(() => shown.filter(isPlaced), [shown]);
  const placed = useMemo(() => parks.filter(isPlaced), [parks]);
  return (
    <>
      <ParkFilters parks={parks} features={features} onChange={setFeatures} />
      <ParkCount parks={shown} />
      {placed.length > 0 && <ParkMap parks={pins} frame={placed} label="公園の地図" />}
      <PositionNote parks={parks} />
      <UnknownNote features={features} />
      {shown.length === 0 ? (
        <NoMatchingParks onClear={() => setFeatures([])} />
      ) : (
        <ParkList parks={shown} />
      )}
    </>
  );
}
