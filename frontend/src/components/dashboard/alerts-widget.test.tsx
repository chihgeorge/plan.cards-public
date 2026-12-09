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
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  getAllBenefits,
  getDismissedAlerts: vi.fn(async () => []),
}));
vi.mock("@/hooks/use-timezone", () => ({ useToday: () => new Date(2026, 11, 26) }));
vi.mock("@/hooks/use-app-store", () => {
  const state = {
    selectedProfileId: "1",
    profiles: [{ id: 1, name: "Primary" }],
    cards: [{ id: 7, profile_id: 1, card_name: "Test Card", status: "active", annual_fee: 0, bonuses: [] }],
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
