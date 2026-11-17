// @vitest-environment node
// Value: protects=the build's commit label comes from Vercel's SHA (7 chars) when no explicit hash is set;
// fails_when=the VERCEL_GIT_COMMIT_SHA fallback is removed, not shortened, or put ahead of NEXT_PUBLIC_COMMIT_HASH;
// why_new=no test loads next.config.ts; seam=none;
// no_claim=that Vercel sets the variable at build time or that the UI shows it (env stubbed)
import { afterEach, describe, expect, it, vi } from "vitest";

const commitHash = async () => {
  vi.resetModules();
  return (await import("../next.config")).default.env?.NEXT_PUBLIC_COMMIT_HASH;
};

describe("next.config commit hash", () => {
  afterEach(() => vi.unstubAllEnvs());

  it("uses the short Vercel commit SHA when no explicit hash is set", async () => {
    vi.stubEnv("NEXT_PUBLIC_COMMIT_HASH", "");
    vi.stubEnv("VERCEL_GIT_COMMIT_SHA", "0123456789abcdef0123456789abcdef01234567");
    expect(await commitHash()).toBe("0123456");
  });

  it("prefers an explicit NEXT_PUBLIC_COMMIT_HASH over the Vercel SHA", async () => {
    vi.stubEnv("NEXT_PUBLIC_COMMIT_HASH", "explicit");
    vi.stubEnv("VERCEL_GIT_COMMIT_SHA", "0123456789abcdef0123456789abcdef01234567");
    expect(await commitHash()).toBe("explicit");
  });
});
