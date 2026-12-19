import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

// Indexa's interface is a static site that the `indexa` command serves from
// localhost, next to its API, so builds are a static export copied into the
// Python package (see scripts/copy-to-package.mjs).
//
// In `next dev`, /api/* is proxied to a running `indexa --no-browser`, so the
// interface can be developed with hot reload. Override the target with
// INDEXA_API_URL.
export default function config(phase: string): NextConfig {
  const base: NextConfig = {
    turbopack: {
      rules: {
        "*.css": {
          loaders: ["@tailwindcss/turbopack"],
          as: "*.css",
        },
      },
    },
  };

  if (phase === PHASE_DEVELOPMENT_SERVER) {
    const apiUrl = process.env.INDEXA_API_URL ?? "http://localhost:8484";
    return {
      ...base,
      async rewrites() {
        return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
      },
    };
  }

  return {
    ...base,
    output: "export",
    trailingSlash: true, // /tools/x/index.html, which the Python static server finds without rewrites
    images: { unoptimized: true },
  };
}
