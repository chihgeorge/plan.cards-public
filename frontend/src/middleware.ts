import { NextRequest, NextResponse } from "next/server";

/**
 * Split deployments only (frontend on Vercel, backend on another host).
 *
 * The backend then has a public address, so the Caddyfile in front of it
 * refuses every request that lacks this shared secret: the API is reachable
 * through this frontend and nowhere else. The `rewrites()` in next.config.ts
 * cannot add a request header, which is why this is a middleware.
 *
 * With BACKEND_PROXY_SECRET unset (Docker Compose, local dev) this does
 * nothing and the next.config.ts rewrite proxies /api as before.
 */
export function middleware(request: NextRequest) {
  const secret = process.env.BACKEND_PROXY_SECRET;
  const backend = process.env.BACKEND_URL;
  if (!secret || !backend) return NextResponse.next();

  const headers = new Headers(request.headers);
  // set(), not append(): a value the browser sent must never reach the backend.
  headers.set("x-proxy-secret", secret);
  // OAuth discovery documents name this site, not the backend's own host.
  headers.set("x-forwarded-host", request.nextUrl.host);
  headers.set("x-forwarded-proto", request.nextUrl.protocol.replace(":", ""));
  const target = new URL(request.nextUrl.pathname + request.nextUrl.search, backend);
  return NextResponse.rewrite(target, { request: { headers } });
}

// The .well-known paths are the OAuth discovery documents for the Claude connector.
export const config = {
  matcher: ["/api/:path*", "/.well-known/oauth-protected-resource/:path*", "/.well-known/oauth-authorization-server"],
};
