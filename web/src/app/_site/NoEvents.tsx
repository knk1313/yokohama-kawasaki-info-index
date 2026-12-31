import { NoEvents as Empty } from "@/area/NoEvents";
import { pageHref, parseEventQuery, type EventQuery, type RawParams } from "@/lib/search/params";

const LIST_PATH = "/events";

export async function thisMonthHref(params: RawParams, count: (query: EventQuery) => Promise<number>): Promise<string | null> {
  const query = parseEventQuery(params);
  if (query.date !== "today" && query.date !== "weekend") return null;
  const found = await count({ ...query, date: "month", page: 1 });
  return found > 0 ? pageHref(LIST_PATH, { ...params, date: "month" }, 1) : null;
}

export function NoEvents({ monthHref }: { monthHref: string | null }) {
  return <Empty monthHref={monthHref} listHref={LIST_PATH} />;
}
