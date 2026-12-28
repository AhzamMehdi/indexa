import type { NextConfig } from "next";

// Published under a folder (https://name.github.io/indexa)? Then every link needs that folder.
const basePath = new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost").pathname.replace(/\/$/, "");

// A static site: `npm run build` writes plain files to out/, for any static host.
const config: NextConfig = {
  output: "export",
  basePath,
  trailingSlash: true,
  images: { unoptimized: true },
  experimental: { cpus: 2 }, // about 30 small pages: more workers only cost memory
  turbopack: { root: __dirname },
};

export default config;
