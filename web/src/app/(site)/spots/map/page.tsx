import type { Metadata } from "next";
import { ParkMapPage, parkMapPageMetadata } from "../../../_site/ParkMapPage";

export async function generateMetadata({ searchParams }: PageProps<"/spots/map">): Promise<Metadata> {
  return parkMapPageMetadata(searchParams);
}

export default function SpotsMapPage({ searchParams }: PageProps<"/spots/map">) {
  return <ParkMapPage searchParams={searchParams} />;
}
