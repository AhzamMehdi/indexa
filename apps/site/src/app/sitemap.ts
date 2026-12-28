import type { MetadataRoute } from "next";
import { COMMANDS } from "@/lib/commands";
import { NAV, SITE_URL } from "@/lib/site";

export const dynamic = "force-static";

export default function sitemap(): MetadataRoute.Sitemap {
  return ["/", ...NAV.map((n) => n.href), ...COMMANDS.map((c) => `/commands/${c.slug}/`)].map((path) => ({ url: SITE_URL + path }));
}
