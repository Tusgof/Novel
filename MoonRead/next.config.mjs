import { shortReaderBooks } from "./lib/chapter-routes.js";
import { getAvailableBookChapters } from "./lib/chapters.js";

// Only published chapter IDs get aliases. Redirect before rendering to keep
// bookmark/review query parameters, then serve the existing static reader.
const routes = Object.values(shortReaderBooks).flatMap((slug) =>
  getAvailableBookChapters(slug).map(({ id, href }) => ({ legacy: `/books/${slug}/read/${id}`, href }))
);

/** @type {import('next').NextConfig} */
const nextConfig = {
  async redirects() {
    return routes.map(({ legacy, href }) => ({ source: legacy, destination: href, permanent: true }));
  },
  async rewrites() {
    return routes.map(({ legacy, href }) => ({ source: href, destination: legacy }));
  },
  output: "standalone",
  poweredByHeader: false,
  turbopack: {
    root: import.meta.dirname,
  },
  experimental: {
    staticGenerationRetryCount: 1,
    staticGenerationMaxConcurrency: 1,
    staticGenerationMinPagesPerWorker: 1000,
  },
};

export default nextConfig;
