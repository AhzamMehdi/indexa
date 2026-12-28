import type { Metadata } from "next";
import { SITE_NAME } from "./site";

const IMAGE = { url: "/og.png", width: 1200, height: 630, alt: "Indexa: see your site the way search and AI do" };

export function pageMeta(path: string, title: string | null, description: string): Metadata {
  return {
    ...(title ? { title } : {}),
    description,
    alternates: { canonical: path },
    openGraph: {
      title: title ?? "Indexa: SEO and AI visibility from your terminal",
      description,
      url: path,
      siteName: SITE_NAME,
      type: "website",
      images: [IMAGE],
    },
    twitter: { card: "summary_large_image" },
  };
}
