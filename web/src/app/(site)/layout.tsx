import "../site.css";
import { gaMeasurementId } from "@/lib/analytics";
import { KeepPlace } from "../_site/GoToHash";
import { GoogleAnalytics } from "../_site/GoogleAnalytics";
import { SiteFooter } from "../_site/SiteFooter";
import { SiteHeader } from "../_site/SiteHeader";
import { SmoothScroll } from "@/area/SmoothScroll";

export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="app">
      <SmoothScroll />
      <KeepPlace />
      <SiteHeader />
      {children}
      <SiteFooter />
      <GoogleAnalytics measurementId={gaMeasurementId()} />
    </div>
  );
}
