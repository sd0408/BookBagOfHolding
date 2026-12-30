import type { NextConfig } from "next";

// "npm run build" writes plain files, which Python sends to the browser. It also replaces this name with HTTP_ROOT,
// see bookbagofholding/web/pages.py
const ROOT = "/__BOOKBAG_ROOT__";

const building: NextConfig = {
  output: "export",
  assetPrefix: `${ROOT}/frontend`,
};

// "npm run dev" shows the new pages itself, and gets everything else from a running copy of Bookbag
const developing: NextConfig = {
  async rewrites() {
    const bookbag = process.env.BOOKBAG_URL ?? "http://127.0.0.1:5299";
    return { beforeFiles: [], afterFiles: [], fallback: [{ source: "/:path*", destination: `${bookbag}/:path*` }] };
  },
};

export default (phase: string): NextConfig => ({
  reactStrictMode: true,
  agentRules: false,
  images: { unoptimized: true },
  turbopack: { root: import.meta.dirname },
  ...(phase === "phase-development-server" ? developing : building),
});
