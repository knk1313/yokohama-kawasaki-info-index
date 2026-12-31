import { PageTitle } from "@/area/PageText";
import { cacheLife, cacheTag } from "next/cache";
import { unstable_rethrow } from "next/navigation";
import { connection } from "next/server";
import { Fragment, Suspense } from "react";
import { EmptyState } from "@/area/EmptyState";
import { categoriesWithRecords } from "../_site/CategoryLinks";
import { HomeContent } from "../_site/HomeContent";
import { HomeHero } from "../_site/HomeHero";
import { calendarDays, stripDays, type CalendarDay } from "@/lib/calendar";
import { HOME_SECTION_SIZE } from "@/lib/home";
import { withRecords } from "@/lib/regions";
import { PUBLIC_CACHE_LIFE, PUBLIC_DATA_TAG } from "@/lib/search/cache";
import { tokyoToday } from "@/lib/search/dates";
import { parseEventQuery, parsePlaceQuery } from "@/lib/search/params";
import { calendarEvents, closuresReadable, hasRecords, listCategories, listCities, regionCounts, searchEvents, searchPlaces, splitEventsReadable } from "@/lib/search/repository";
import { serializeJsonLd, websiteJsonLd } from "@/lib/seo/jsonld";
import { weekendTimetable, type Weekend } from "@/lib/weekend";
import { SITE } from "@/site";


export const metadata = { alternates: { canonical: "/" } };

export default function HomePage() {
  return (
    <main className="app__main">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: serializeJsonLd(websiteJsonLd()) }} />
      <HomeHero>
        <PageTitle>
          {SITE.homeHeading.map((part, index) => (
            <Fragment key={part}>
              {index > 0 && <wbr />}
              {part}
            </Fragment>
          ))}
        </PageTitle>
      </HomeHero>
      <Suspense fallback={<EmptyState>読み込んでいます</EmptyState>}>
        <HomeSections />
      </Suspense>
    </main>
  );
}

async function daysAhead(now: Date): Promise<{ days: CalendarDay[]; weekend: Weekend | null }> {
  try {
    const events = await calendarEvents(now);
    const days = calendarDays(events, now);
    return { days: stripDays(days), weekend: weekendTimetable(days, events, now) };
  } catch (error) {
    unstable_rethrow(error);
    console.error(error);
    cacheLife("seconds");
    return { days: [], weekend: null };
  }
}

async function HomeSections() {
  await connection();
  return <CachedHomeSections day={tokyoToday(new Date())} />;
}

async function CachedHomeSections({}: { day: string }) {
  "use cache";
  cacheLife(PUBLIC_CACHE_LIFE);
  cacheTag(PUBLIC_DATA_TAG);
  const now = new Date();
  const placeCategories = (kind: "facility" | "spot") =>
    categoriesWithRecords(listCategories(kind), (c) => hasRecords(kind, c.slug));
  const [ahead, latest, facilities, spots, cities, event, facility, spot] = await Promise.all([
    daysAhead(now),
    searchEvents(parseEventQuery({ sort: "new" }), now, HOME_SECTION_SIZE),
    searchPlaces("facility", parsePlaceQuery({ sort: "new" }), HOME_SECTION_SIZE),
    searchPlaces("spot", parsePlaceQuery({}), HOME_SECTION_SIZE),
    listCities().then((all) => withRecords(all, regionCounts)),
    categoriesWithRecords(listCategories("event"), (c) => hasRecords("event", c.slug)),
    placeCategories("facility"),
    placeCategories("spot"),
  ]);
  const complete = (await closuresReadable()) && (await splitEventsReadable());
  if (!complete) cacheLife("seconds");
  return (
    <HomeContent
      data={{
        ...ahead,
        latest,
        facilities: facilities.items,
        spots: spots.items,
        cities,
        categories: { event, facility, spot },
      }}
      now={now}
    />
  );
}
