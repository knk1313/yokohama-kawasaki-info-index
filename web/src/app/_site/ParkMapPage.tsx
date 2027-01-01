import { PageTitle } from "@/area/PageText";
import type { Metadata } from "next";
import { cacheLife, cacheTag } from "next/cache";
import { connection } from "next/server";
import { Suspense } from "react";
import { Breadcrumb, SourceAttribution } from "@/components";
import { PARK_MAP_LABEL, PARK_MAP_PATH, chosenWard, parkMapHref, parksByWard, type City, type CityParks, type Park } from "@/lib/parks/parks";
import { PLACE_KINDS } from "@/lib/places";
import { PUBLIC_CACHE_LIFE, PUBLIC_DATA_TAG } from "@/lib/search/cache";
import { toSources, type EntitySourceRow } from "@/lib/search/mappers";
import type { RawParams } from "@/lib/search/params";
import { listCities, listParkSources, listParks, regionCounts } from "@/lib/search/repository";
import { breadcrumbJsonLd, serializeJsonLd, type Crumb } from "@/lib/seo/jsonld";
import { regionMetadata } from "@/lib/seo/metadata";
import { ParkFinder } from "./ParkFinder";
import { SITE } from "@/site";
import { EmptyState } from "@/area/EmptyState";
import { LinkList } from "@/area/LinkList";
import { PageSection } from "@/area/Sections";

const headingOf = (ward: City | null) => `${ward?.name ?? SITE.around}の${PARK_MAP_LABEL}`;

export function parkMapMetadata(count: number, ward: City | null): Metadata {
  return regionMetadata(
    PARK_MAP_PATH,
    ward ? headingOf(ward) : `${headingOf(null)}（遊具・砂場・駐車場）`,
    `${ward?.name ?? SITE.covered}の公園${count > 0 ? `${count}件` : ""}の一覧。${ward ? "" : `${SITE.regionWord}ごとに、`}遊具、砂場、駐車場の有無で絞り込めます。`,
    count > 0 && !ward,
  );
}

async function parkCount(region: string): Promise<number> {
  return (await regionCounts(region)).find(({ kind, category_slug }) => kind === "spot" && category_slug === "park")?.count ?? 0;
}

async function offeredWards() {
  const cities = await listCities();
  const counts = await Promise.all(cities.map(async ({ slug }) => [slug, await parkCount(slug)] as const));
  return { cities, offered: parksByWard(new Map(counts), cities) };
}

export async function parkMapPageMetadata(searchParams: Promise<RawParams>): Promise<Metadata> {
  await connection();
  const [{ cities, offered }, params, everywhere] = await Promise.all([offeredWards(), searchParams, parkCount("")]);
  const ward = chosenWard(offered, cities, params);
  return parkMapMetadata(ward?.count ?? everywhere, ward);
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
      <PageTitle>{headingOf(ward)}</PageTitle>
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

const wardLinks = (cities: readonly CityParks[]) =>
  cities.flatMap((city) => city.wards.map((ward) => ({ href: parkMapHref(ward.slug), label: `${ward.name}（${ward.count}件）` })));

export function ParkWards({ cities }: { cities: readonly CityParks[] }) {
  const divided = cities.some((city) => city.wards.some(({ slug }) => slug !== city.slug));
  return (
    <>
      <ParkMapHead ward={null} />
      {cities.length === 0 && <EmptyState>公園はまだありません。</EmptyState>}
      {divided
        ? cities.map((city) => (
            <PageSection key={city.slug} heading={`${city.name}（${city.count}件）`}>
              <LinkList links={wardLinks([city])} />
            </PageSection>
          ))
        : cities.length > 0 && <LinkList links={wardLinks(cities)} />}
    </>
  );
}

async function CachedParkMap({ ward }: { ward: City | null }) {
  "use cache";
  cacheLife(PUBLIC_CACHE_LIFE);
  cacheTag(PUBLIC_DATA_TAG);
  if (!ward) return <ParkWards cities={(await offeredWards()).offered} />;
  const [parks, sources] = await Promise.all([listParks(ward.slug), listParkSources(ward.slug)]);
  return <ParkMapContent ward={ward} parks={parks} sources={sources} />;
}

async function ChosenParkMap({ searchParams }: { searchParams: Promise<RawParams> }) {
  await connection();
  const [{ cities, offered }, params] = await Promise.all([offeredWards(), searchParams]);
  const ward = chosenWard(offered, cities, params);
  return <CachedParkMap ward={ward && { slug: ward.slug, name: ward.name }} />;
}

export function ParkMapPage({ searchParams }: { searchParams: Promise<RawParams> }) {
  return (
    <main className="app__main">
      <Suspense fallback={<EmptyState>公園を読み込んでいます</EmptyState>}>
        <ChosenParkMap searchParams={searchParams} />
      </Suspense>
    </main>
  );
}
