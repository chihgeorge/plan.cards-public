// Value: protects=the earn-back section shows exact credits, certificates and a points range separately, and marking a certificate used sends the date and optional price in cents; fails_when=points show as one figure, a price is sent in dollars, or an empty price is sent as 0; why_new=new section; seam=none; no_claim=server verdict math (api mocked)
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Card, CardValue } from "@/types";
import { formatRange, isStale } from "./fee-value-section";

const cert = { id: 3, card_id: 7, template_key: "anniversary_free_night", period_start: "2026-04-10", kind: "free_night" as const,
  name: "Anniversary Free Night", issued_on: "2026-04-10", issued_estimated: true, expires_on: "2027-04-10",
  value_cents: 24000, value_source: "Frequent Miler RRV, 2026-12", points: null, program: null,
  redeemed_on: null, redeemed_value_cents: null, notes: null, created_at: "2026-04-10T00:00:00" };

const value: CardValue = {
  card_id: 7, card_name: "Test Card", basis: "fee_year", window_start: "2026-04-10", window_end: "2027-04-10", is_current: true, days_left: 123,
  fee_cents: 39500, fee_expected: false, credits_cents: 30000, certificates_cents: 0, signup_cash_cents: 0,
  points_low_cents: 14500, points_high_cents: 18500, realized_cents: 30000, verdict: "earned_with_points", short_by_cents: 0,
  redeemed: [], in_hand: [cert], expired_unused: [], programs_reviewed: "2026-12",
  points_items: [{ name: "Anniversary Miles", points: 10000, program: "capital_one", program_name: "Capital One Miles",
    cpp_low: 1.45, cpp_high: 1.85, low_cents: 14500, high_cents: 18500 }],
};

const getCardValue = vi.hoisted(() => vi.fn());
const updateCardCertificate = vi.hoisted(() => vi.fn(async () => ({})));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()), getCardValue, updateCardCertificate,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { FeeValueSection } from "./fee-value-section";

const card = { id: 7, annual_fee: 395 } as Card;

test("shows exact credits and a points range, and the verdict badge", async () => {
  getCardValue.mockResolvedValue(value);
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  expect(await screen.findByText("Earned back with points")).toBeInTheDocument();
  expect(screen.getByText("$300")).toBeInTheDocument();
  expect(screen.getByText("$145–185")).toBeInTheDocument();
  expect(screen.getByText("Returned $300 of a $395 fee")).toBeInTheDocument();
  // Value: protects=an empty expired_unused list shows no "Expired unused" heading; fails_when=the length guard is dropped; why_new=only the non-empty case was tested; seam=none; no_claim=none
  expect(screen.queryByText("Expired unused")).not.toBeInTheDocument();
  expect(screen.queryByText(/has not posted yet/)).not.toBeInTheDocument();
});

test("labels a fee that has not posted yet as expected", async () => {
  getCardValue.mockResolvedValue({ ...value, fee_expected: true });
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  expect(await screen.findByText("The fee has not posted yet, so this uses the card's annual fee.")).toBeInTheDocument();
});

test("marking a certificate used sends the price in cents, and null when left empty", async () => {
  getCardValue.mockResolvedValue(value);
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark used" }));
  fireEvent.change(screen.getByLabelText("Date used"), { target: { value: "2026-11-01" } });
  fireEvent.change(screen.getByLabelText("Actual cash price ($, optional)"), { target: { value: "310.50" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(updateCardCertificate).toHaveBeenCalledWith(7, 3, { redeemed_on: "2026-11-01", redeemed_value_cents: 31050 }));

  updateCardCertificate.mockClear();
  fireEvent.click(await screen.findByRole("button", { name: "Mark used" }));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(updateCardCertificate).toHaveBeenCalledWith(7, 3, expect.objectContaining({ redeemed_value_cents: null })));
});

// Value: protects=a certificate that lapsed unused is listed as lost with its expiry date and value; fails_when=expired_unused is not rendered or loses the date; why_new=new list; seam=none; no_claim=which certificates count as expired (backend test)
test("lists certificates that expired unused", async () => {
  getCardValue.mockResolvedValue({ ...value, in_hand: [], expired_unused: [{ ...cert, expires_on: "2026-12-01" }] });
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  expect(await screen.findByText("Expired unused")).toBeInTheDocument();
  expect(screen.getByText("Anniversary Free Night")).toBeInTheDocument();
  expect(screen.getByText(/Expired Dec 1, 2026 · \$240/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Mark used" })).not.toBeInTheDocument();
});

test("formatRange and isStale", () => {
  expect(formatRange(14500, 18500)).toBe("$145–185");
  expect(formatRange(24000, 24000)).toBe("$240");
  expect(isStale("2026-12", new Date(2027, 11, 1))).toBe(false);
  expect(isStale("2026-12", new Date(2028, 1, 1))).toBe(true);
});

// Generated by /ship coverage audit.
// Value: protects=the "Previous fee year" toggle asks the server for back=1 and says so when there is none, an old review stamp shows the warning, "Mark unused" sends redeemed_on null, and the toggle stays on an empty year; fails_when=the toggle hides on an empty year, the toggle refetches back=0, the empty state shows the "no fee posted" text, the stale warning is never rendered, or unmarking sends a date; why_new=existing tests cover only the current year and marking used; seam=none; no_claim=server verdict math (api mocked)
test("previous fee year, stale point values, and mark unused", async () => {
  const redeemed = { ...cert, redeemed_on: "2026-11-01" };
  getCardValue.mockReset();
  getCardValue.mockImplementation(async (_id: number, back: number) =>
    back === 0 ? { ...value, programs_reviewed: "2020-01", in_hand: [], redeemed: [redeemed] } : null);
  updateCardCertificate.mockClear();
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  expect(await screen.findByText(/Point values were last reviewed 2020-01/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Mark unused" }));
  await waitFor(() => expect(updateCardCertificate).toHaveBeenCalledWith(7, 3, { redeemed_on: null }));

  fireEvent.click(screen.getByRole("button", { name: "Previous fee year" }));
  expect(await screen.findByText("No earlier fee year.")).toBeInTheDocument();
  expect(getCardValue).toHaveBeenLastCalledWith(7, 1);

  // The toggle stays on the empty year, so the current year is one click away.
  fireEvent.click(screen.getByRole("button", { name: "This fee year" }));
  expect(await screen.findByText(/Point values were last reviewed 2020-01/)).toBeInTheDocument();
});

// Generated by /ship coverage audit.
// Value: protects=a price that is not a dollar amount shows an error and sends nothing; fails_when=the parse guard in save() is removed, so a null or NaN price is sent as "used at $0"; why_new=existing tests enter only valid or empty prices; seam=none; no_claim=toast wording on screen (sonner mocked)
test("an invalid price shows an error and saves nothing", async () => {
  const { toast } = await import("sonner");
  getCardValue.mockReset();
  getCardValue.mockResolvedValue(value);
  updateCardCertificate.mockClear();
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Mark used" }));
  fireEvent.change(screen.getByLabelText("Actual cash price ($, optional)"), { target: { value: "abc" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Price must be a dollar amount"));
  expect(updateCardCertificate).not.toHaveBeenCalled();
});

test("a calendar-year card names the year instead of fee-year dates", async () => {
  getCardValue.mockReset();
  getCardValue.mockResolvedValue({ ...value, basis: "calendar_year", window_start: "2026-01-01", window_end: "2027-01-01", days_left: 23 });
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  expect(await screen.findByText("Calendar year 2026 · 23 days left")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "This year" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Previous year" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "This fee year" })).not.toBeInTheDocument();
});

test("an empty previous calendar year keeps the calendar wording", async () => {
  getCardValue.mockReset();
  getCardValue.mockImplementation(async (_id: number, back: number) =>
    back === 0 ? { ...value, basis: "calendar_year", window_start: "2026-01-01", window_end: "2027-01-01" } : null);
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Previous year" }));
  expect(await screen.findByText("No earlier year.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "This year" })).toBeInTheDocument();
});

// Generated by /ship coverage audit.
// Value: protects=a past calendar year is labelled by its year without days left; fails_when=the past-year branch shows days left or fee-year dates; why_new=only the current calendar year label was tested; seam=none; no_claim=zh-TW wording
test("a past calendar year names the year without days left", async () => {
  getCardValue.mockReset();
  getCardValue.mockImplementation(async (_id: number, back: number) => ({
    ...value, basis: "calendar_year", is_current: back === 0, days_left: back === 0 ? 23 : 0,
    window_start: back === 0 ? "2026-01-01" : "2025-01-01", window_end: back === 0 ? "2027-01-01" : "2026-01-01",
  }));
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "Previous year" }));
  expect(await screen.findByText("Calendar year 2025")).toBeInTheDocument();
  expect(screen.queryByText(/days left/)).not.toBeInTheDocument();
});

// Value: protects=an issued, unused certificate counted toward the earn-back shows "Unused, expires" and offers no "Mark unused"; fails_when=the row shows a blank date, or the unmark button appears on a certificate that was never marked used; why_new=unused certificates now count (owner decision 2026-12-10); seam=none; no_claim=server verdict math (api mocked)
test("an unused certificate that counts shows its expiry and no unmark button", async () => {
  getCardValue.mockReset();
  // Extended by /ship coverage audit. Value: protects=an unused certificate without an expiry reads "Unused"; fails_when=the no-expiry fallback shows "Unused, expires" with a blank date; why_new=the case above always has an expiry; seam=none; no_claim=none beyond protects
  const undated = { ...cert, id: 4, name: "Retention night", expires_on: null };
  getCardValue.mockResolvedValue({ ...value, certificates_cents: 24000, realized_cents: 54000, redeemed: [cert, undated] });
  render(<FeeValueSection card={card} accentTint="" expanded onToggleExpand={() => {}} />);
  expect(await screen.findByText(/Unused, expires/)).toBeInTheDocument();
  expect(screen.getByText("Retention night · Unused")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Mark unused" })).not.toBeInTheDocument();
});
