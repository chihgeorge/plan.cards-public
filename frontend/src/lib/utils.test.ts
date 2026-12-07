// Value: protects=dollar input becomes integer cents and cents format back as dollars; fails_when=float error leaks into cents (0.29 -> 28) or sub-cent / junk input is accepted; why_new=benefit amounts moved to cents; seam=none; no_claim=formatCurrency itself
import { expect, test } from "vitest";
import { useLocaleStore } from "@/lib/i18n";
import { zhTW } from "@/lib/locales/zh-TW";
import { formatCents, parseDollarsToCents, parseMoneyField } from "./utils";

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

// Value: protects=parseMoneyField's error names the field in English byte-for-byte and in zh-TW with {label} filled; fails_when=the vars object is dropped (message shows a literal "{label}"), the English wording drifts, or the zh-TW lookup is bypassed; why_new=parseMoneyField had no test; seam=none; no_claim=the label itself being translated by callers
test("parseMoneyField error names the field in the current language", () => {
  useLocaleStore.setState({ locale: "en" });
  expect(parseMoneyField("12", "Monthly fee")).toBe(12);
  expect(() => parseMoneyField("12.5", "Monthly fee")).toThrow(/^Monthly fee must be a whole dollar amount$/);
  useLocaleStore.setState({ locale: "zh-TW" });
  try {
    const expected = zhTW["{label} must be a whole dollar amount"].replace("{label}", "月費");
    expect(() => parseMoneyField("abc", "月費")).toThrow(expected);
  } finally {
    useLocaleStore.setState({ locale: "en" });
  }
});
