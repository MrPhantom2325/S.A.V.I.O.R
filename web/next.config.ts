import type { NextConfig } from "next";

// Static export: the same `out/` runs offline on a laptop (`npm run present`) and on any static
// host. Set NEXT_PUBLIC_BASE_PATH (e.g. "/major-project-bmsce") for a GitHub Pages sub-path.
const basePath = process.env.NEXT_PUBLIC_BASE_PATH || "";

const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  basePath: basePath || undefined,
  reactStrictMode: true,
  devIndicators: false,
};

export default config;
