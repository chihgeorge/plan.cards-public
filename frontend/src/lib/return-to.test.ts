// Value: protects=signing in from the consent page returns there once, and only to /connect; fails_when=the path is lost, reused, or any stored path (an open redirect) is followed; why_new=new helper; seam=sessionStorage; no_claim=which sign-in paths call it
import { beforeEach, expect, test } from "vitest";
import { rememberReturnTo, takeReturnTo } from "./return-to";

beforeEach(() => sessionStorage.clear());

test("returns to the consent page once", () => {
  rememberReturnTo("/connect?request=abc");
  expect(takeReturnTo("/summary")).toBe("/connect?request=abc");
  expect(takeReturnTo("/summary")).toBe("/summary");
});

test("ignores anything but the consent page", () => {
  rememberReturnTo("/cards");
  expect(takeReturnTo("/summary")).toBe("/summary");
  sessionStorage.setItem("returnTo", "https://evil.example");
  expect(takeReturnTo("/")).toBe("/");
});
