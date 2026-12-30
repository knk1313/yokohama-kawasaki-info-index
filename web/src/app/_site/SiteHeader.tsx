import Link from "next/link";
import { SiteNav } from "./SiteNav";
import { SiteSearch } from "./SiteSearch";
import { SITE } from "@/site";

export function SiteHeader() {
  return (
    <header className="app__header">
      <Link className="app__logo" href="/">
        {SITE.name}
      </Link>
      <SiteNav />
      <SiteSearch />
    </header>
  );
}
