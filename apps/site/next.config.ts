import type { NextConfig } from "next";

// A static site: `npm run build` writes plain files to out/, for any static host.
const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  experimental: { cpus: 2 }, // about 30 small pages: more workers only cost memory
  turbopack: { root: __dirname },
};

export default config;
