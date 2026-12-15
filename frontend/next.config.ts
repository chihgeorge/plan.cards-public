import type { NextConfig } from "next";
import { execSync } from "child_process";

const commitHash = process.env.NEXT_PUBLIC_COMMIT_HASH || process.env.VERCEL_GIT_COMMIT_SHA?.slice(0, 7) || (() => {
  try {
    return execSync("git rev-parse --short HEAD").toString().trim();
  } catch {
    return "dev";
  }
})();

const backendUrl = process.env.BACKEND_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  env: {
    NEXT_PUBLIC_COMMIT_HASH: commitHash,
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backendUrl}/api/:path*`,
      },
      // OAuth discovery for the Claude connector (claude.ai looks for these at the site root).
      {
        source: "/.well-known/oauth-protected-resource/:path*",
        destination: `${backendUrl}/.well-known/oauth-protected-resource/:path*`,
      },
      {
        source: "/.well-known/oauth-authorization-server",
        destination: `${backendUrl}/.well-known/oauth-authorization-server`,
      },
    ];
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
