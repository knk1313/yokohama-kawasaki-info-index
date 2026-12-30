"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { PARK_FEATURES, filterParks, isPlaced, unknownFeatureNote, type Park, type ParkFeature } from "@/lib/parks/parks";
import { placePath } from "@/lib/search/mappers";
import { FeatureName, ParkFeatures } from "./ParkFeatures";
import { ParkMap } from "./ParkMap";
import "./ParkFinder.css";

export function ParkFilters({ parks, features, onChange }: { parks: readonly Park[]; features: readonly ParkFeature[]; onChange: (features: ParkFeature[]) => void }) {
  return (
    <div className="app__park-filters" role="group" aria-label="設備と料金">
      {PARK_FEATURES.filter((feature) => parks.some((park) => park.features.includes(feature))).map((feature) => {
        const on = features.includes(feature);
        return (
          <button key={feature} type="button" aria-pressed={on} onClick={() => onChange(on ? features.filter((f) => f !== feature) : [...features, feature])}>
            <FeatureName feature={feature} size={16} />
          </button>
        );
      })}
    </div>
  );
}

export function ParkCount({ parks }: { parks: readonly Park[] }) {
  const unplaced = parks.filter((park) => !isPlaced(park)).length;
  return (
    <p className="app__park-count" role="status">
      {parks.length}件{unplaced > 0 && unplaced < parks.length && <span>（{unplaced}件は地図に印なし）</span>}
    </p>
  );
}

function ParkLink({ park }: { park: Park }) {
  return (
    <Link href={placePath("spot", park.id)} prefetch={false}>
      {park.name}
    </Link>
  );
}

export function ParkList({ parks }: { parks: readonly Park[] }) {
  return (
    <ul className="app__park-list">
      {parks.map((park) => (
        <li key={park.id}>
          <ParkLink park={park} />
          <ParkFeatures features={park.features} />
        </li>
      ))}
    </ul>
  );
}

export function PositionNote({ parks }: { parks: readonly Park[] }) {
  if (!parks.some(isPlaced)) return null;
  return (
    <p className="app__guide-note">
      印はおおよその位置。
      {parks.some((park) => park.approximate) && "一部は国土交通省「街区レベル位置参照情報」（2025年）を加工して作成。"}
    </p>
  );
}

export function UnknownNote({ features }: { features: readonly ParkFeature[] }) {
  const note = unknownFeatureNote(features);
  return note && <p className="app__guide-note">{note}</p>;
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
        <p className="app__empty">
          条件に合う公園はありません。
          <button type="button" className="app__park-clear" onClick={() => setFeatures([])}>
            条件をクリア
          </button>
        </p>
      ) : (
        <ParkList parks={shown} />
      )}
    </>
  );
}
