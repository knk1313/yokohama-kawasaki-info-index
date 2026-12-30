import Link from "next/link";
import { Fragment } from "react";
import { ShadeLegend, shadeClass } from "@/components";
import { regionPath } from "@/lib/regions";
import { SITE } from "@/site";
import { CITY_STEPS, CITY_TILE_GROUPS, TILE_COLUMNS, type CityTile } from "@/site/city-tiles";
import "./CityTiles.css";

export interface CityWithCounts {
  slug: string;
  name: string;
  events: number;
  total: number;
}

const TILED = new Set(CITY_TILE_GROUPS.flatMap(({ slug, tiles }) => [slug, ...tiles.map((tile) => tile.slug)]));

function TileName({ label }: { label: string }) {
  return label.split("|").map((part, index) => (
    <Fragment key={part}>
      {index > 0 && <wbr />}
      {part}
    </Fragment>
  ));
}

function Tile({ tile, city, withTotal }: { tile: CityTile; city: CityWithCounts; withTotal: boolean }) {
  return (
    <li
      className={`app__city-tile ${shadeClass(city.events, CITY_STEPS)}`}
      style={{ gridArea: `${tile.row} / ${tile.col} / span ${tile.rows ?? 1} / span ${tile.cols ?? 1}` }}
    >
      <Link className="app__city-link" href={regionPath(tile.slug)}>
        <TileName label={tile.label} />
      </Link>
      <span>{`催し ${city.events}件`}</span>
      {withTotal && <span>{`全体 ${city.total}件`}</span>}
    </li>
  );
}

export function CityTiles({ cities, withTotal = false }: { cities: readonly CityWithCounts[]; withTotal?: boolean }) {
  const known = new Map(cities.map((city) => [city.slug, city]));
  const groups = CITY_TILE_GROUPS.map((group) => ({
    ...group,
    tiles: group.tiles.flatMap((tile) => {
      const city = known.get(tile.slug);
      return city ? [{ tile, city }] : [];
    }),
  })).filter(({ tiles }) => tiles.length > 0);
  const withZero = groups.some(({ tiles }) => tiles.some(({ city }) => city.events === 0));
  const others = cities.filter(({ slug }) => !TILED.has(slug));
  return (
    <>
      {groups.length > 0 && (
        <div className="app__city-maps">
          {groups.map(({ slug, name, tiles }) => (
            <div key={slug} className="app__city-map">
              <h3 className="app__city-name">
                <Link href={regionPath(slug)}>{name}</Link>
              </h3>
              <ul
                className={withTotal ? "app__city-tiles has-total" : "app__city-tiles"}
                style={{ gridTemplateColumns: `repeat(${TILE_COLUMNS}, minmax(0, 1fr))` }}
              >
                {tiles.map(({ tile, city }) => (
                  <Tile key={tile.slug} tile={tile} city={city} withTotal={withTotal} />
                ))}
              </ul>
            </div>
          ))}
          <div className="app__city-legend">
            <ShadeLegend label="これからの催し" steps={CITY_STEPS} withZero={withZero} />
            <p className="app__city-note">上が北。位置はおおよそです。{withZero && SITE.noEventsNote}</p>
          </div>
        </div>
      )}
      {others.length > 0 && (
        <ul className="app__links app__city-more">
          {others.map((city) => (
            <li key={city.slug}>
              <Link href={regionPath(city.slug)}>{city.name}</Link>
              {` 催し ${city.events}件`}
              {withTotal && ` 全体 ${city.total}件`}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
