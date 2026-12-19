import type { Metadata } from "next";

export const SITE_NAME = "indexa"; // working name: change in one place
export const SITE_TAGLINE = "Free SEO and AI visibility tools";
export const SITE_DESCRIPTION =
  "Free, open-source tools to audit your website and check how search engines and AI systems can find, read and describe it. No sign-up.";

/** Public origin of the site, used for canonical URLs, the sitemap and social cards. Set SITE_URL when deploying. */
export const SITE_URL = (process.env.SITE_URL ?? "http://localhost:3000").replace(/\/+$/, "");

export const OG_IMAGE = { url: "/opengraph-image", width: 1200, height: 630, alt: `${SITE_NAME}: ${SITE_TAGLINE}` };

/**
 * Per-page metadata: canonical URL plus Open Graph and Twitter cards.
 * Nested `openGraph` objects replace the parent's rather than merging, so
 * every page sets the full set here.
 */
export function pageMetadata({ title, description, path }: { title?: string; description: string; path: string }): Metadata {
  const ogTitle = title ?? `${SITE_NAME}: ${SITE_TAGLINE}`;
  return {
    ...(title ? { title } : {}),
    description,
    alternates: { canonical: path },
    openGraph: { title: ogTitle, description, url: path, siteName: SITE_NAME, type: "website", locale: "en", images: [OG_IMAGE] },
    twitter: { card: "summary_large_image", title: ogTitle, description, images: [OG_IMAGE.url] },
  };
}

/** Serialises JSON-LD for a <script> tag; escaping "<" prevents breaking out of the tag. */
export function jsonLd(data: object): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
