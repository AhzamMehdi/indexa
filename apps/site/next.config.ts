import type { NextConfig } from "next";

// A static site: `npm run build` writes plain files to out/, for any static host.
const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  turbopack: { root: __dirname },
};

export default config;
