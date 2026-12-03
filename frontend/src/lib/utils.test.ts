// Value: protects=dollar input becomes integer cents and cents format back as dollars; fails_when=float error leaks into cents (0.29 -> 28) or sub-cent / junk input is accepted; why_new=benefit amounts moved to cents; seam=none; no_claim=formatCurrency itself
import { expect, test } from "vitest";
import { formatCents, parseDollarsToCents } from "./utils";

test("parseDollarsToCents", () => {
  expect(parseDollarsToCents("15")).toBe(1500);
  expect(parseDollarsToCents("7.5")).toBe(750);
  expect(parseDollarsToCents("0.29")).toBe(29);
  expect(parseDollarsToCents("$1,200.05")).toBe(120005);
  expect(parseDollarsToCents(".5")).toBe(50);
  expect(parseDollarsToCents("")).toBeNull();
  expect(parseDollarsToCents("1.234")).toBeNull();
  expect(parseDollarsToCents("abc")).toBeNull();
});

test("formatCents", () => {
  expect(formatCents(1500)).toBe("$15");
  expect(formatCents(750)).toBe("$7.50");
  expect(formatCents(123456789)).toBe("$1,234,567.89");
  expect(formatCents(-750)).toBe("-$7.50");
  expect(formatCents(null)).toBe("—");
});
