import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";
import { TOOLS } from "@/lib/tools";

export default function sitemap(): MetadataRoute.Sitemap {
  return ["/", "/tools", "/about", ...TOOLS.map((tool) => `/tools/${tool.slug}`)].map((path) => ({
    url: `${SITE_URL}${path === "/" ? "/" : path}`,
  }));
}
