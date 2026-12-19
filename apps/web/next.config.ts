import type { NextConfig } from "next";

// The Python API (`indexa serve`) does all fetching and auditing. Proxying
// /api/* through Next.js keeps the browser on one origin, so no CORS setup is
// needed. Override the target with INDEXA_API_URL.
const apiUrl = process.env.INDEXA_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default nextConfig;
