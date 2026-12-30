import type { Metadata } from "next";
import { cacheLife, cacheTag } from "next/cache";
import Link from "next/link";
import { Suspense } from "react";
import { Breadcrumb, SourceAttribution } from "@/components";
import { PARK_MAP_LABEL, PARK_MAP_PATH, chosenWard, parkMapHref, parksByWard, parksIn, type City, type CityParks, type Park } from "@/lib/parks/parks";
import { PLACE_KINDS } from "@/lib/places";
import { PUBLIC_CACHE_LIFE, PUBLIC_DATA_TAG } from "@/lib/search/cache";
import { toSources, type EntitySourceRow } from "@/lib/search/mappers";
import type { RawParams } from "@/lib/search/params";
import { listCities, listParkSources, listParks } from "@/lib/search/repository";
import { breadcrumbJsonLd, serializeJsonLd, type Crumb } from "@/lib/seo/jsonld";
import { regionMetadata } from "@/lib/seo/metadata";
import { ParkFinder } from "./ParkFinder";
import { SITE } from "@/site";

const headingOf = (ward: City | null) => `${ward?.name ?? SITE.around}の${PARK_MAP_LABEL}`;

export function parkMapMetadata(count: number, ward: City | null): Metadata {
  return regionMetadata(
    PARK_MAP_PATH,
    ward ? headingOf(ward) : `${headingOf(null)}（遊具・砂場・駐車場）`,
    `${ward?.name ?? SITE.covered}の公園${count > 0 ? `${count}件` : ""}の一覧。${ward ? "" : `${SITE.regionWord}ごとに、`}遊具、砂場、駐車場の有無で絞り込めます。`,
    count > 0 && !ward,
  );
}

export async function parkMapPageMetadata(searchParams: Promise<RawParams>): Promise<Metadata> {
  const [parks, params] = await Promise.all([listParks(), searchParams]);
  const ward = chosenWard(parks, params);
  return parkMapMetadata(ward ? parksIn(parks, ward.slug).length : parks.length, ward);
}

function ParkMapHead({ ward }: { ward: City | null }) {
  const crumbs: Crumb[] = [
    { label: "ホーム", href: "/" },
    { label: PLACE_KINDS.spot.label, href: PLACE_KINDS.spot.path },
    { label: PARK_MAP_LABEL, href: ward ? PARK_MAP_PATH : undefined },
    ...(ward ? [{ label: ward.name }] : []),
  ];
  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(breadcrumbJsonLd(crumbs, parkMapHref(ward?.slug))) }} />
      <Breadcrumb items={crumbs} />
      <h1 className="app__page-title">{headingOf(ward)}</h1>
    </>
  );
}

export function ParkMapContent({ ward, parks, sources }: { ward: City; parks: readonly Park[]; sources: readonly Omit<EntitySourceRow, "retrieved_at">[] }) {
  return (
    <>
      <ParkMapHead ward={ward} />
      <ParkFinder key={ward.slug} parks={parks} />
      {sources.length > 0 && <SourceAttribution sources={toSources(sources)} />}
    </>
  );
}

export function ParkWards({ cities }: { cities: readonly CityParks[] }) {
  return (
    <>
      <ParkMapHead ward={null} />
      {cities.length === 0 && <p className="app__empty">公園はまだありません。</p>}
      {cities.map((city) => (
        <section key={city.slug} className="app__section">
          <div className="app__section-head">
            <h2>{`${city.name}（${city.count}件）`}</h2>
          </div>
          <ul className="app__links">
            {city.wards.map((ward) => (
              <li key={ward.slug}>
                <Link href={parkMapHref(ward.slug)}>{`${ward.name}（${ward.count}件）`}</Link>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

async function CachedParkMap({ ward }: { ward: City | null }) {
  "use cache";
  cacheLife(PUBLIC_CACHE_LIFE);
  cacheTag(PUBLIC_DATA_TAG);
  const parks = await listParks();
  if (!ward) return <ParkWards cities={parksByWard(parks, await listCities())} />;
  return <ParkMapContent ward={ward} parks={parksIn(parks, ward.slug)} sources={await listParkSources(ward.slug)} />;
}

async function ChosenParkMap({ searchParams }: { searchParams: Promise<RawParams> }) {
  const params = await searchParams;
  return <CachedParkMap ward={chosenWard(await listParks(), params)} />;
}

export function ParkMapPage({ searchParams }: { searchParams: Promise<RawParams> }) {
  return (
    <main className="app__main">
      <Suspense fallback={<p className="app__empty">公園を読み込んでいます</p>}>
        <ChosenParkMap searchParams={searchParams} />
      </Suspense>
    </main>
  );
}
