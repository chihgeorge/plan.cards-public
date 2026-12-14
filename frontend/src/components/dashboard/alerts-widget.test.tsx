// Value: protects=an unused credit whose period ends within 10 days shows in Upcoming Alerts with its charge-by date;
// fails_when=credit alerts are not built, ignore the 10-day window, or show used-up credits; why_new=alerts had no
// credit type; seam=none; no_claim=dismissing (api mocked)
import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { BenefitSummaryItem } from "@/types";

const item = (over: Partial<BenefitSummaryItem>): BenefitSummaryItem => ({
  id: 1, card_id: 7, benefit_name: "Dining Credit", benefit_amount: 1000, frequency: "monthly",
  reset_type: "calendar", benefit_type: "credit", from_template: false, retired: false,
  notes: null, amount_used: 500, period_start: "2026-12-01", period_end: "2026-12-31",
  days_until_reset: 6, safe_by_date: "2026-12-27", reset_label: null, created_at: "2026-01-15T00:00:00",
  used_this_year: 0, card_name: "Test Card", issuer: "Test", last_digits: null, template_id: null,
  card_image: null, profile_id: 1, profile_name: "Primary",
  ...over,
});

const getAllBenefits = vi.hoisted(() => vi.fn());
const getDismissedAlerts = vi.hoisted(() => vi.fn(async () => [] as string[]));
const getCertificatesInHand = vi.hoisted(() => vi.fn(async () => [] as unknown[]));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  getAllBenefits,
  getCertificatesInHand,
  getDismissedAlerts,
}));
vi.mock("@/hooks/use-timezone", () => ({ useToday: () => new Date(2026, 11, 26) }));
vi.mock("@/hooks/use-app-store", () => {
  const state = {
    selectedProfileId: "1",
    profiles: [{ id: 1, name: "Primary" }],
    cards: [
      { id: 7, profile_id: 1, card_name: "Test Card", status: "active", annual_fee: 0, bonuses: [] },
      { id: 8, profile_id: 1, card_name: "Closed Card", status: "closed", annual_fee: 0, bonuses: [] },
    ],
  };
  return { useAppStore: () => state };
});

import { AlertsWidget } from "./alerts-widget";

test("an unused credit ending soon shows with its charge-by date; others stay out", async () => {
  getAllBenefits.mockResolvedValue([
    item({}),
    item({ id: 2, benefit_name: "Hotel Credit", days_until_reset: 20 }),
    item({ id: 3, benefit_name: "Used Credit", amount_used: 1000 }),
    item({ id: 4, benefit_name: "Spend Goal", benefit_type: "spend_threshold" }),
  ]);
  render(<AlertsWidget />);
  expect(await screen.findByText("$5 left on Dining Credit")).toBeInTheDocument();
  expect(screen.getByText(/Charge by Dec 27, 2026/)).toBeInTheDocument();
  expect(screen.queryByText(/Hotel Credit|Used Credit|Spend Goal/)).not.toBeInTheDocument();
});

// protects=an unused certificate expiring within 30 days shows in Upcoming Alerts; fails_when=certificate alerts are
// not built, ignore the 30-day window, or show one not issued yet; no_claim=redeemed ones (the API leaves them out)
test("an issued certificate expiring within 30 days shows; later or not-yet-issued ones stay out", async () => {
  getAllBenefits.mockResolvedValue([]);
  const cert = (id: number, name: string, issued_on: string, expires_on: string) => ({
    id, card_id: 7, name, issued_on, expires_on, kind: "free_night", redeemed_on: null,
  });
  getCertificatesInHand.mockResolvedValue([
    cert(1, "Free Night Award", "2025-12-30", "2027-01-10"),
    cert(2, "Later Night", "2026-06-01", "2027-06-01"),
    cert(3, "Future Night", "2026-12-30", "2027-01-05"),
  ]);
  render(<AlertsWidget />);
  expect(await screen.findByText("Free Night Award expires unused")).toBeInTheDocument();
  expect(screen.getByText(/15d left/)).toBeInTheDocument();
  expect(screen.queryByText(/Later Night|Future Night/)).not.toBeInTheDocument();
});

// protects=two certificates on one card with the same expiry dismiss separately, and a closed card's certificate never
// alerts; fails_when=certId leaves the dismiss key or the active-card check goes; no_claim=server persistence (api mocked)
test("a dismissed certificate hides only itself; a closed card's certificate stays out", async () => {
  getAllBenefits.mockResolvedValue([]);
  getDismissedAlerts.mockResolvedValue(["certificate-7-2027-01-10-1"]);
  const cert = (id: number, card_id: number, name: string) => ({
    id, card_id, name, issued_on: "2025-12-30", expires_on: "2027-01-10", kind: "free_night", redeemed_on: null,
  });
  getCertificatesInHand.mockResolvedValue([
    cert(1, 7, "First Night"), cert(2, 7, "Second Night"), cert(3, 8, "Closed Night"),
  ]);
  render(<AlertsWidget />);
  expect(await screen.findByText("Second Night expires unused")).toBeInTheDocument();
  expect(screen.queryByText(/First Night|Closed Night/)).not.toBeInTheDocument();
});
