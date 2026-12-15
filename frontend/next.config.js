/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  // `/api/v1/*` is proxied to FastAPI by the BFF route handler in
  // `src/app/api/v1/[...path]/route.ts` (see BACKEND_API_URL there).
};

module.exports = nextConfig;
