// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { middleware } from "./middleware";

const request = () =>
  new NextRequest("https://cards.example.com/api/cards?profile_id=1", {
    headers: { "x-proxy-secret": "sent-by-browser" },
  });

describe("middleware", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("does nothing when no proxy secret is configured", () => {
    vi.stubEnv("BACKEND_PROXY_SECRET", "");
    vi.stubEnv("BACKEND_URL", "https://api.example.com");
    const res = middleware(request());
    expect(res.headers.get("x-middleware-rewrite")).toBeNull();
    expect(res.headers.get("x-middleware-next")).toBe("1");
  });

  it("proxies /api to the backend with the secret, replacing any client value", () => {
    vi.stubEnv("BACKEND_PROXY_SECRET", "s3cret");
    vi.stubEnv("BACKEND_URL", "https://api.example.com");
    const res = middleware(request());
    expect(res.headers.get("x-middleware-rewrite")).toBe(
      "https://api.example.com/api/cards?profile_id=1",
    );
    expect(res.headers.get("x-middleware-request-x-proxy-secret")).toBe("s3cret");
    // The secret goes to the backend only, never back to the browser.
    expect(res.headers.get("x-proxy-secret")).toBeNull();
  });

  // Value: protects=a secret without BACKEND_URL leaves /api to the next.config rewrite;
  // fails_when=the BACKEND_URL guard is dropped and new URL(path, undefined) throws on every /api call;
  // why_new=the no-op test above only unsets the secret; seam=none;
  // no_claim=that the next.config rewrite then reaches a backend (middleware called directly)
  it("does nothing when the secret is set but BACKEND_URL is not", () => {
    vi.stubEnv("BACKEND_PROXY_SECRET", "s3cret");
    vi.stubEnv("BACKEND_URL", "");
    const res = middleware(request());
    expect(res.headers.get("x-middleware-rewrite")).toBeNull();
    expect(res.headers.get("x-middleware-next")).toBe("1");
  });

  // Value: protects=the browser's own headers (session cookie) still reach the backend when proxied;
  // fails_when=the forwarded headers are built fresh instead of copied, so every API call arrives logged out;
  // why_new=the proxy test above asserts only the secret header; seam=none;
  // no_claim=that Vercel and Caddy pass the cookie on (reads Next's x-middleware-request-* override headers)
  it("forwards the browser's other request headers to the backend", () => {
    vi.stubEnv("BACKEND_PROXY_SECRET", "s3cret");
    vi.stubEnv("BACKEND_URL", "https://api.example.com");
    const req = new NextRequest("https://cards.example.com/api/cards", {
      headers: { cookie: "session=abc" },
    });
    const res = middleware(req);
    expect(res.headers.get("x-middleware-request-cookie")).toBe("session=abc");
  });
});
